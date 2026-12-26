// The list of numerical methods. To add one: write its file, include it, add its line.
#pragma once
#include <functional>
#include <map>
#include "exact.hpp"
#include "exponential_euler.hpp"
#include "implicit.hpp"
#include "runge_kutta.hpp"

namespace col {

template <class S> std::unique_ptr<Solver> make_solver() { return std::make_unique<S>(); }

inline std::map<std::string, std::function<std::unique_ptr<Solver>()>>& solvers() {
    static std::map<std::string, std::function<std::unique_ptr<Solver>()>> list = {
        {"exact", make_solver<Exact>},
        {"exponential_euler", make_solver<ExponentialEuler>},
        {"implicit", make_solver<Implicit>},
        {"rk2", make_solver<Rk2>},
        {"rk4", make_solver<Rk4>},
    };
    return list;
}

}  // namespace col
