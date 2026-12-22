#pragma once

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <limits>
#include <random>
#include <string>
#include <utility>
#include <vector>

using Clock = std::chrono::steady_clock;
using Length = std::int64_t;
using Route = std::vector<int>;
using Mask = std::uint64_t;

struct Matrix {
    int n;
    std::vector<std::uint32_t> weights;
    Length operator()(int a, int b) const {
        return weights[static_cast<std::size_t>(a) * n + b];
    }
};

struct Settings {
    std::string mode;
    std::uint64_t budget, seed, memory, trace_step;
    double p0, ratio;
    int temperature_samples;
};

struct Point {
    std::uint64_t k, worse, accepted;
    Length current, best;
    double temperature;
};

struct Result {
    std::string status = "ok";
    Route initial, best;
    Length initial_length = -1, best_length = -1, lower = -1;
    std::uint64_t evaluated = 0, initialization = 0, temperature_evaluations = 0;
    std::uint64_t worse = 0, accepted_worse = 0, states = 0, transitions = 0;
    std::uint64_t places = 0, dp_bytes = 0, predicted_bytes = 0, completed_states = 0;
    double t0 = 0, tf = 0, positive_delta = 0, temperature_ms = 0, proof_ms = -1;
    std::uint64_t positive_samples = 0, candidate_hash = 0;
    std::vector<Point> trace;
};

inline double milliseconds(Clock::time_point start) {
    return std::chrono::duration<double, std::milli>(Clock::now() - start).count();
}

inline constexpr std::uint64_t start_salt = 0x243f6a8885a308d3ULL;
inline constexpr std::uint64_t move_salt = 0x13198a2e03707344ULL;
inline constexpr std::uint64_t temp_salt = 0xa4093822299f31d0ULL;
inline constexpr std::uint64_t accept_salt = 0x082efa98ec4e6c89ULL;

inline std::uint64_t uniform_index(std::mt19937_64& engine, std::uint64_t count) {
    const std::uint64_t threshold = (0 - count) % count;
    std::uint64_t x;
    do { x = engine(); } while (x < threshold);
    return x % count;
}

inline double uniform_unit(std::mt19937_64& engine) {
    return static_cast<double>(engine() >> 11) * 0x1.0p-53;
}

inline std::pair<int, int> choose_edges(int n, std::mt19937_64& engine) {
    const int a = static_cast<int>(uniform_index(engine, n));
    const int b = (a + 2 + static_cast<int>(uniform_index(engine, n - 3))) % n;
    return {std::min(a, b), std::max(a, b)};
}

inline Length cycle_length(const Matrix& matrix, const Route& route) {
    Length length = 0;
    for (int i = 0; i < matrix.n; ++i)
        length += matrix(route[i], route[(i + 1) % matrix.n]);
    return length;
}

inline Length delta(const Matrix& matrix, const Route& route, int i, int j) {
    const int a = route[i], b = route[i + 1], c = route[j], d = route[(j + 1) % matrix.n];
    return matrix(a, c) + matrix(b, d) - matrix(a, b) - matrix(c, d);
}

struct Temperature {
    double initial = 0, representative_delta = 0;
    std::uint64_t positives = 0;
};

Temperature estimate_temperature(const Matrix&, const Route&, const Settings&);
Result local_search(const Matrix&, const Settings&, Clock::time_point, bool annealing);
void describe_held_karp(const Matrix&, Result&);
void held_karp(const Matrix&, const Settings&, Clock::time_point, Result&);
Length lower_bound(const Matrix&, bool one_tree);
bool verify_moves(const Matrix&, std::uint64_t seed);
