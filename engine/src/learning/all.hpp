// The list of built-in learning rules. To add one: write its file, include it, add its line.
#pragma once
#include <functional>
#include <map>
#include <memory>
#include "reward_test.hpp"
#include "stdp.hpp"

namespace col {

template <class R> std::unique_ptr<Rule> make_rule() { return std::make_unique<R>(); }

inline std::map<std::string, std::function<std::unique_ptr<Rule>()>>& rules() {
    static std::map<std::string, std::function<std::unique_ptr<Rule>()>> list = {
        {"reward_test", make_rule<RewardTest>},
        {"stdp", make_rule<Stdp>},
    };
    return list;
}

}  // namespace col
