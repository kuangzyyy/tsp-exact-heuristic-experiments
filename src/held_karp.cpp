#include "common/tsp.hpp"

#include <memory>
#if defined(_MSC_VER)
#include <intrin.h>
#endif

namespace {
int lowest_index(Mask mask) {
#if defined(_MSC_VER) && defined(_M_X64)
    unsigned long index;
    _BitScanForward64(&index, mask);
    return static_cast<int>(index);
#elif defined(__GNUC__) || defined(__clang__)
    return __builtin_ctzll(mask);
#else
    int index = 0;
    while (!(mask & 1)) { mask >>= 1; ++index; }
    return index;
#endif
}

std::size_t packed_index(Mask set, int endpoint, Mask stride) {
    const Mask below = (Mask{1} << endpoint) - 1;
    const Mask compressed = (set & below) | ((set >> 1) & ~below);
    return static_cast<std::size_t>(static_cast<Mask>(endpoint) * stride + compressed);
}
}

void describe_held_karp(const Matrix& matrix, Result& result) {
    const int m = matrix.n - 1;
    if (m < 2 || m > 49) return;
    const Mask stride = Mask{1} << (m - 1);
    result.states = result.places = m * stride;
    result.transitions = static_cast<Mask>(m) * (m - 1) * (stride >> 1);
    result.dp_bytes = result.places * (sizeof(std::uint32_t) + sizeof(std::uint8_t));
    // Matrix plus headroom for process image, allocator, and small route buffers.
    result.predicted_bytes = result.dp_bytes + matrix.weights.capacity() * sizeof(std::uint32_t)
                             + 16 * 1024 * 1024;
}

void held_karp(const Matrix& matrix, const Settings& settings, Clock::time_point start, Result& result) {
    describe_held_karp(matrix, result);
    if (!result.predicted_bytes || result.predicted_bytes > settings.memory) {
        result.status = "memory_limit_predicted";
        return;
    }
    constexpr auto inf = std::numeric_limits<std::uint32_t>::max();
    const auto max_edge = *std::max_element(matrix.weights.begin(), matrix.weights.end());
    if (static_cast<std::uint64_t>(max_edge) * matrix.n >= inf) {
        result.status = "cost_overflow";
        return;
    }
    const int m = matrix.n - 1;
    const Mask stride = Mask{1} << (m - 1);
    const Mask full = (stride << 1) - 1;
    std::unique_ptr<std::uint32_t[]> dp(new std::uint32_t[result.places]);
    std::unique_ptr<std::uint8_t[]> parent(new std::uint8_t[result.places]);
    for (Mask set = 1; set <= full; ++set) {
        if ((set & 255) == 1 && milliseconds(start) >= settings.budget) {
            result.status = "timeout";
            return;
        }
        for (Mask ends = set; ends; ends &= ends - 1) {
            const int j = lowest_index(ends);
            const Mask prev = set ^ (Mask{1} << j);
            const auto index = packed_index(set, j, stride);
            std::uint32_t best = inf;
            int predecessor = 255;
            if (!prev) best = static_cast<std::uint32_t>(matrix(0, j + 1));
            for (Mask candidates = prev; candidates; candidates &= candidates - 1) {
                const int i = lowest_index(candidates);
                const auto candidate = dp[packed_index(prev, i, stride)]
                                       + static_cast<std::uint32_t>(matrix(i + 1, j + 1));
                if (candidate < best) { best = candidate; predecessor = i; }
            }
            dp[index] = best;
            parent[index] = static_cast<std::uint8_t>(predecessor);
            ++result.completed_states;
        }
    }
    std::uint32_t best = inf;
    int end = -1;
    for (int j = 0; j < m; ++j) {
        const auto value = dp[packed_index(full, j, stride)] + matrix(j + 1, 0);
        if (value < best) { best = static_cast<std::uint32_t>(value); end = j; }
    }
    result.proof_ms = milliseconds(start);
    if (result.proof_ms >= settings.budget) {
        result.proof_ms = -1;
        result.status = "timeout";
        return;
    }
    Route route(matrix.n, 0);
    Mask set = full;
    for (int i = m; i > 0; --i) {
        route[i] = end + 1;
        const auto previous = parent[packed_index(set, end, stride)];
        set ^= Mask{1} << end;
        end = previous;
    }
    result.best = std::move(route);
    result.best_length = best;
}
