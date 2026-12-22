#include "common/tsp.hpp"

Temperature estimate_temperature(const Matrix& matrix, const Route& route, const Settings& settings) {
    std::mt19937_64 engine(settings.seed ^ temp_salt);
    double sum = 0;
    std::uint64_t positives = 0;
    for (int k = 0; k < settings.temperature_samples; ++k) {
        const auto [i, j] = choose_edges(matrix.n, engine);
        const Length change = delta(matrix, route, i, j);
        if (change > 0) { sum += static_cast<double>(change); ++positives; }
    }
    const double estimate = positives ? sum / positives : 1;
    return {-estimate / std::log(settings.p0), estimate, positives};
}
