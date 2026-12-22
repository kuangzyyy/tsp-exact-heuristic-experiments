#include "common/tsp.hpp"

namespace {
Route nearest_neighbor(const Matrix& matrix, std::uint64_t seed, std::uint64_t& evaluations) {
    std::mt19937_64 engine(seed ^ start_salt);
    Route route;
    route.reserve(matrix.n);
    std::vector<bool> used(matrix.n);
    route.push_back(static_cast<int>(uniform_index(engine, matrix.n)));
    used[route.back()] = true;
    for (int step = 1; step < matrix.n; ++step) {
        int next = -1;
        Length nearest = std::numeric_limits<Length>::max();
        for (int j = 0; j < matrix.n; ++j) {
            if (used[j]) continue;
            ++evaluations;
            const auto distance = matrix(route.back(), j);
            if (distance < nearest) { nearest = distance; next = j; }
        }
        route.push_back(next);
        used[next] = true;
    }
    return route;
}
}

Result local_search(const Matrix& matrix, const Settings& settings,
                    Clock::time_point start, bool annealing) {
    Result result;
    Route route = nearest_neighbor(matrix, settings.seed, result.initialization);
    result.initial = result.best = route;
    Length current = cycle_length(matrix, route);
    result.initial_length = result.best_length = current;
    const bool timed = settings.mode == "time";
    const double log_ratio = std::log(settings.ratio);
    double temperature = 0, multiplier = 1;
    if (annealing && (!timed || milliseconds(start) < settings.budget)) {
        const auto since = Clock::now();
        const auto estimate = estimate_temperature(matrix, route, settings);
        result.t0 = temperature = estimate.initial;
        result.positive_delta = estimate.representative_delta;
        result.positive_samples = estimate.positives;
        result.temperature_evaluations = settings.temperature_samples;
        result.temperature_ms = milliseconds(since);
        if (!timed) multiplier = std::exp(log_ratio / settings.budget);
    }
    std::mt19937_64 moves(settings.seed ^ move_salt), accepts(settings.seed ^ accept_salt);
    auto checkpoint = [&] {
        result.trace.push_back({result.evaluated, result.worse, result.accepted_worse,
                                current, result.best_length, temperature});
    };
    if (settings.trace_step) {
        if (!timed) result.trace.reserve(settings.budget / settings.trace_step + 2);
        checkpoint();
    }
    for (std::uint64_t k = 0; ; ++k) {
        if (timed) {
            const double elapsed = milliseconds(start) / settings.budget;
            if (elapsed >= 1) break;
            if (annealing) temperature = result.t0 * std::exp(log_ratio * elapsed);
        } else if (k == settings.budget) {
            break;
        }
        const auto [i, j] = choose_edges(matrix.n, moves);
        result.candidate_hash = result.candidate_hash * 1099511628211ULL
                              + static_cast<std::uint64_t>(i) * matrix.n + j + 1;
        const Length change = delta(matrix, route, i, j);
        bool accepted = change <= 0;
        if (change > 0) {
            ++result.worse;
            if (annealing && uniform_unit(accepts) < std::exp(-static_cast<double>(change) / temperature)) {
                accepted = true;
                ++result.accepted_worse;
            }
        }
        if (accepted) {
            std::reverse(route.begin() + i + 1, route.begin() + j + 1);
            current += change;
            if (current < result.best_length) {
                result.best_length = current;
                result.best = route;
            }
        }
        ++result.evaluated;
        if (annealing && !timed) temperature *= multiplier;
        if (settings.trace_step && result.evaluated % settings.trace_step == 0) checkpoint();
    }
    if (annealing && timed && result.t0 > 0) temperature = result.t0 * settings.ratio;
    result.tf = temperature;
    if (settings.trace_step && result.trace.back().k != result.evaluated) checkpoint();
    return result;
}

bool verify_moves(const Matrix& matrix, std::uint64_t seed) {
    std::uint64_t attempted = 0;
    const auto initial = nearest_neighbor(matrix, seed, attempted);
    const auto original = cycle_length(matrix, initial);
    for (int i = 0; i < matrix.n; ++i) {
        for (int j = i + 2; j < matrix.n; ++j) {
            if (i == 0 && j == matrix.n - 1) continue;
            Route changed = initial;
            std::reverse(changed.begin() + i + 1, changed.begin() + j + 1);
            if (cycle_length(matrix, changed) - original != delta(matrix, initial, i, j))
                return false;
        }
    }
    return true;
}
