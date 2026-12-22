#include "common/tsp.hpp"

#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>

#ifdef _WIN32
#define NOMINMAX
#include <windows.h>
#include <psapi.h>
#else
#include <sys/resource.h>
#endif

namespace {
Matrix read_matrix(const std::string& file) {
    std::ifstream input(file);
    Matrix matrix{};
    if (!(input >> matrix.n) || matrix.n < 4 || matrix.n > 10000)
        throw std::runtime_error("Invalid matrix order");
    matrix.weights.resize(static_cast<std::size_t>(matrix.n) * matrix.n);
    for (auto& weight : matrix.weights) {
        Length value;
        if (!(input >> value) || value < 0 || value > std::numeric_limits<std::uint32_t>::max())
            throw std::runtime_error("Invalid matrix entry");
        weight = static_cast<std::uint32_t>(value);
    }
    std::string extra;
    if (input >> extra) throw std::runtime_error("Unexpected matrix entries");
    for (int i = 1; i < matrix.n; ++i) {
        for (int j = 0; j < i; ++j) {
            if (matrix(i, j) != matrix(j, i))
                throw std::runtime_error("Expected symmetric matrix");
        }
    }
    return matrix;
}

double peak_mib() {
#ifdef _WIN32
    PROCESS_MEMORY_COUNTERS counters{};
    if (!GetProcessMemoryInfo(GetCurrentProcess(), &counters, sizeof(counters))) return -1;
    return static_cast<double>(counters.PeakWorkingSetSize) / (1024 * 1024);
#else
    rusage usage{};
    if (getrusage(RUSAGE_SELF, &usage)) return -1;
#if defined(__APPLE__)
    return static_cast<double>(usage.ru_maxrss) / (1024 * 1024);
#else
    return static_cast<double>(usage.ru_maxrss) / 1024;
#endif
#endif
}

bool cap_memory(std::uint64_t bytes) {
#ifdef _WIN32
    HANDLE job = CreateJobObjectW(nullptr, nullptr);
    if (!job) return false;
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION info{};
    info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_PROCESS_MEMORY;
    info.ProcessMemoryLimit = static_cast<SIZE_T>(bytes);
    const bool applied = SetInformationJobObject(job, JobObjectExtendedLimitInformation,
                                                  &info, sizeof(info))
                         && AssignProcessToJobObject(job, GetCurrentProcess());
    CloseHandle(job);
    return applied;
#else
    const rlim_t limit = static_cast<rlim_t>(bytes);
    const rlimit cap{limit, limit};
    return setrlimit(RLIMIT_AS, &cap) == 0;
#endif
}

void numeric(double x) {
    if (x < 0 || !std::isfinite(x)) std::cout << "null";
    else std::cout << x;
}

void route(const Route& stops) {
    std::cout << '[';
    for (int stop : stops) std::cout << stop << ',';
    if (!stops.empty()) std::cout << stops.front();
    std::cout << ']';
}

void print(const Result& r, const Settings& s, const std::string& algo,
           double elapsed, double peak, bool capped) {
    const bool sa = algo == "sa";
    std::cout << std::setprecision(12) << "{\"status\":\"" << r.status
              << "\",\"runtime_ms\":" << elapsed << ",\"peak_memory_mb\":";
    numeric(peak);
    std::cout << ",\"os_memory_cap\":" << (capped ? "true" : "false")
              << ",\"evaluated_candidates\":" << r.evaluated
              << ",\"initialization_evaluations\":" << r.initialization + r.temperature_evaluations
              << ",\"nearest_neighbor_comparisons\":" << r.initialization
              << ",\"temperature_evaluations\":" << r.temperature_evaluations
              << ",\"temperature_ms\":" << r.temperature_ms
              << ",\"initial_length\":";
    if (r.initial_length < 0) std::cout << "null"; else std::cout << r.initial_length;
    std::cout << ",\"best_length\":";
    if (r.best_length < 0) std::cout << "null"; else std::cout << r.best_length;
    std::cout << ",\"lower_bound\":";
    if (r.lower < 0) std::cout << "null"; else std::cout << r.lower;
    std::cout << ",\"initial_temperature\":";
    numeric(sa && r.t0 > 0 ? r.t0 : -1);
    std::cout << ",\"final_temperature\":";
    numeric(sa && r.t0 > 0 ? r.tf : -1);
    std::cout << ",\"cooling_ratio\":";
    numeric(sa ? s.ratio : -1);
    std::cout << ",\"positive_delta_estimate\":";
    numeric(sa && r.t0 > 0 ? r.positive_delta : -1);
    std::cout << ",\"positive_samples\":" << r.positive_samples
              << ",\"proposed_worse_count\":" << r.worse
              << ",\"accepted_worse_count\":" << r.accepted_worse
              << ",\"worse_acceptance_rate\":";
    numeric(r.worse ? static_cast<double>(r.accepted_worse) / r.worse : -1);
    std::cout << ",\"theoretical_states\":" << r.states << ",\"theoretical_transitions\":" << r.transitions
              << ",\"allocated_state_slots\":" << r.places << ",\"dp_payload_bytes\":" << r.dp_bytes
              << ",\"predicted_memory_bytes\":" << r.predicted_bytes
              << ",\"completed_states\":" << r.completed_states
              << ",\"candidate_position_hash\":\"" << r.candidate_hash << "\""
              << ",\"proof_ms\":";
    numeric(r.proof_ms);
    std::cout << ",\"initial_route\":";
    route(r.initial);
    std::cout << ",\"best_route\":";
    route(r.best);
    std::cout << ",\"trace\":[";
    bool first = true;
    for (const auto& p : r.trace) {
        if (!first) std::cout << ',';
        first = false;
        std::cout << '[' << p.k << ',' << p.current << ',' << p.best << ',' << p.temperature
                  << ',' << p.worse << ',' << p.accepted << ']';
    }
    std::cout << "]}\n";
}
}

int main(int argc, char** argv) {
    try {
        if (argc != 11)
            throw std::runtime_error("Usage: tsp matrix algorithm mode budget seed p0 ratio samples memory trace_step");
        const std::string algo = argv[2];
        const Settings settings{argv[3], std::stoull(argv[4]), std::stoull(argv[5]),
                                std::stoull(argv[9]), std::stoull(argv[10]), std::stod(argv[6]),
                                std::stod(argv[7]), std::stoi(argv[8])};
        if ((settings.mode != "eval" && settings.mode != "time") || !settings.budget ||
            !(settings.p0 > 0 && settings.p0 < 1) || !(settings.ratio > 0 && settings.ratio < 1) ||
            settings.temperature_samples <= 0 || !settings.memory)
            throw std::runtime_error("Invalid settings");
        const Matrix matrix = read_matrix(argv[1]);
        if (algo == "verify_moves") return verify_moves(matrix, settings.seed) ? 0 : 3;
        const bool capped = algo == "hk" && cap_memory(settings.memory);
        Result result;
        const auto start = Clock::now();
        try {
            if (algo == "hk") held_karp(matrix, settings, start, result);
            else if (algo == "greedy" || algo == "sa")
                result = local_search(matrix, settings, start, algo == "sa");
            else if (algo == "mst" || algo == "one_tree")
                result.lower = lower_bound(matrix, algo == "one_tree");
            else throw std::runtime_error("Unknown algorithm");
        } catch (const std::bad_alloc&) {
            result.status = "memory_limit_actual";
        }
        const double elapsed = milliseconds(start);
        print(result, settings, algo, elapsed, peak_mib(), capped);
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 2;
    }
}
