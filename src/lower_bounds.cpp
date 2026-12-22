#include "common/tsp.hpp"

namespace {
Length prim(const Matrix& matrix, int first) {
    const auto inf = std::numeric_limits<Length>::max();
    std::vector<Length> distance(matrix.n, inf);
    std::vector<bool> used(matrix.n, false);
    distance[first] = 0;
    Length total = 0;
    for (int k = first; k < matrix.n; ++k) {
        int next = -1;
        for (int i = first; i < matrix.n; ++i)
            if (!used[i] && (next < 0 || distance[i] < distance[next])) next = i;
        total += distance[next];
        used[next] = true;
        for (int i = first; i < matrix.n; ++i)
            if (!used[i]) distance[i] = std::min(distance[i], matrix(next, i));
    }
    return total;
}
}

Length lower_bound(const Matrix& matrix, bool one_tree) {
    if (!one_tree) return prim(matrix, 0);
    auto a = std::numeric_limits<Length>::max(), b = a;
    for (int i = 1; i < matrix.n; ++i) {
        const auto cost = matrix(0, i);
        if (cost < a) { b = a; a = cost; }
        else if (cost < b) b = cost;
    }
    return prim(matrix, 1) + a + b;
}
