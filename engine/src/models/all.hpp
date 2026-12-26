// The list of built-in neuron models. To add one: write its file, include it, add its line.
#pragma once
#include <functional>
#include <map>
#include "izhikevich.hpp"
#include "lif.hpp"

namespace col {

template <class M> std::unique_ptr<Model> make_model() { return std::make_unique<M>(); }

inline std::map<std::string, std::function<std::unique_ptr<Model>()>>& models() {
    static std::map<std::string, std::function<std::unique_ptr<Model>()>> list = {
        {"izhikevich", make_model<Izhikevich>},
        {"lif", make_model<Lif>},
    };
    return list;
}

}  // namespace col
