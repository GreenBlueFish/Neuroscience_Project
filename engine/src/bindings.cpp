// The bridge to Python. It passes arrays and numbers only, and never a file.
#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>
#include "models/all.hpp"
#include "network.hpp"
#include "solvers/all.hpp"

namespace py = pybind11;
using namespace col;
template <class T> using Array = py::array_t<T, py::array::c_style | py::array::forcecast>;

template <class T> std::vector<T> vec(const Array<T>& a) { return {a.data(), a.data() + a.size()}; }
template <class T> py::array_t<T> arr(const std::vector<T>& v) { return py::array_t<T>(v.size(), v.data()); }

// A neuron model written in Python. It sees whole rows of cells as NumPy arrays.
struct PythonModel : Model {
    py::object self;
    int waits;                          // which setting is the refractory time, or -1

    PythonModel(py::object object, int count, int refractory) : self(std::move(object)), waits(refractory) {
        variables = count;
    }
    ~PythonModel() override { py::gil_scoped_acquire gil; self = py::object(); }

    static py::array_t<double> look(std::size_t rows, std::size_t n, const double* data) {
        auto out = py::array_t<double>({rows, n}, data, py::none());
        out.attr("flags").attr("writeable") = false;
        return out;
    }
    void copy(py::object from, std::size_t size, double* to) {
        auto a = Array<double>::ensure(from);
        if (!a || std::size_t(a.size()) != size) throw std::invalid_argument("a Python model gave back the wrong shape");
        std::copy(a.data(), a.data() + size, to);
    }
    void begin(std::size_t n, double* y) override {
        py::gil_scoped_acquire gil;
        copy(self.attr("_begin")(look(variables, n, y)), variables * n, y);
    }
    void slope(std::size_t n, const double* y, const double* current, double* dy) override {
        py::gil_scoped_acquire gil;
        copy(self.attr("_slope")(look(variables, n, y), look(1, n, current)), variables * n, dy);
    }
    void crossed(std::size_t n, const double* y, char* out) override {
        py::gil_scoped_acquire gil;
        auto a = Array<bool>::ensure(self.attr("_spikes")(look(variables, n, y)));
        if (!a || std::size_t(a.size()) != n) throw std::invalid_argument("a Python model gave back the wrong shape");
        std::copy(a.data(), a.data() + n, out);
    }
    void reset(std::size_t n, double* y, const char* spiked) override {
        py::gil_scoped_acquire gil;
        py::array_t<bool> mask(n);
        std::copy(spiked, spiked + n, mask.mutable_data());
        copy(self.attr("_after_spike")(look(variables, n, y), mask), variables * n, y);
    }
    bool has_jacobian() const override { return py::hasattr(self.attr("model"), "slope_change"); }
    void jacobian(std::size_t n, const double* y, const double* current, double* out) override {
        py::gil_scoped_acquire gil;
        copy(self.attr("_slope_change")(look(variables, n, y), look(1, n, current)),
             variables * (variables + 1) * n, out);
    }
    const Row* refractory() const override { return waits < 0 ? nullptr : &settings[waits]; }
};

struct Engine {
    Network net;
    explicit Engine(double h) : net(h) {}

    Cells& cells(int p) { return *net.populations.at(p); }
    Wire& wire(int w) { return net.wires.at(w); }
    Input& input(int i) { return net.inputs.at(i); }

    int add_population(std::size_t n, py::object model, int variables, int refractory,
                       std::vector<Array<double>> settings, std::vector<Array<double>> dendrite, int pieces) {
        auto c = std::make_unique<Cells>();
        c->n = n;
        c->pieces = pieces;
        if (py::isinstance<py::str>(model)) c->model = models().at(model.cast<std::string>())();
        else c->model = std::make_unique<PythonModel>(model, variables, refractory);
        for (auto& row : settings) c->model->settings.push_back(vec(row));
        Row* rows[] = {&c->leak, &c->capacitance, &c->link_soma, &c->link, &c->rest};
        for (std::size_t k = 0; k < dendrite.size(); ++k) *rows[k] = vec(dendrite[k]);
        return net.add(std::move(c));
    }

    // Makes a wire. With `at`, it takes the place of that one, for new weights or delays.
    void add_wire(const std::string& rule, u64 key, double p, u64 count, std::array<u64, 4> ends, bool self,
                  double sign, u64 weight_key, Spread weight, u64 delay_key, Spread delay,
                  std::vector<std::array<u64, 4>> origins, std::vector<std::array<u64, 4>> landings, bool wide,
                  int at) {
        const u32 reach = at < 0 ? 0 : wire(at).longest();
        Ends e{ends[0], ends[1], ends[2], ends[3], self};
        Synapses s = draw(rule, e, key, p, count);
        std::vector<double> w(s.source.size());
        std::vector<u32> d(s.source.size());
        for (u64 i = 0; i < w.size(); ++i) {
            w[i] = weight.draw(weight_key, i);
            d[i] = u32(std::max(1.0, std::floor(delay.draw(delay_key, i) / net.h + 0.5)));
        }
        Wire out;
        out.sign = sign;
        for (auto& o : origins) out.origins.push_back({int(o[0]), o[1], o[2], o[3]});
        for (auto& l : landings) out.landings.push_back({l[0], int(l[1]), l[2], int(l[3])});
        out.sort(std::move(s.source), std::move(s.target), std::move(w), std::move(d), e.n_from,
                 wide || e.n_to > 0xFFFFFFFFull);
        if (at < 0) { net.wires.push_back(std::move(out)); return; }
        wire(at) = std::move(out);
        net.rebuild_travelling(wire(at), reach);
    }

    void set_wire(int w, py::object weight, py::object delay) {
        Wire& out = wire(w);
        if (!weight.is_none()) out.weight = vec(weight.cast<Array<double>>());
        if (!delay.is_none()) {
            const u32 reach = out.longest();
            std::vector<u64> source(out.weight.size()), target(out.weight.size());
            for (u64 s = 0; s + 1 < out.start.size(); ++s)
                for (u64 k = out.start[s]; k < out.start[s + 1]; ++k) source[k] = s;
            for (u64 k = 0; k < target.size(); ++k) target[k] = out.target(k);
            out.sort(std::move(source), std::move(target), out.weight, vec(delay.cast<Array<u32>>()),
                     out.start.size() - 1, !out.target64.empty());
            net.rebuild_travelling(out, reach);
        }
    }

    void add_input(int kind, int population, int part, int channel, u64 first, u64 count, u64 shift,
                   std::vector<u64> keys, Array<double> size, Array<double> weight, Array<double> begin,
                   Array<double> end) {
        net.inputs.push_back({Input::Kind(kind), population, part, channel, first, count, shift, keys,
                              vec(size), vec(weight), vec(begin), vec(end)});
        if (kind == Input::current) cells(population).has_extra = true;
    }
};

PYBIND11_MODULE(_engine, m) {
    m.doc() = "The C++ core. Use colengine.Engine instead of this.";
    m.def("philox", [](std::array<u32, 4> c, u32 k0, u32 k1) { return philox(c, k0, k1); });
    m.def("uniform", &uniform, py::arg("key"), py::arg("i"), py::arg("t") = 0);
    m.def("gaussian", &gaussian);
    m.def("draw", [](Spread s, u64 key, u64 first, std::size_t n) {
        Row out(n);
        for (std::size_t i = 0; i < n; ++i) out[i] = s.draw(key, first + i);
        return arr(out);
    });
    m.def("solvers", [] { std::vector<std::string> out; for (auto& s : solvers()) out.push_back(s.first); return out; });
    m.def("models", [] { std::vector<std::string> out; for (auto& s : models()) out.push_back(s.first); return out; });

    py::class_<Spread>(m, "Spread").def(py::init([](double mean, double sd, double low, double high, bool above) {
        Spread s; s.mean = mean; s.sd = sd; s.low = low; s.high = high; s.above = above; return s;
    }));
    py::class_<State>(m, "State").def_readonly("step", &State::step);

    py::class_<Engine>(m, "Engine")
        .def(py::init<double>())
        .def("add_population", &Engine::add_population)
        .def("channel", [](Engine& e, int p, int part, bool alpha, double tau) { return e.cells(p).channel(part, alpha, tau); })
        .def("start", [](Engine& e, int p, const std::string& solver, Array<double> y) {
            e.cells(p).start(e.net.h, solvers().at(solver)(), vec(y));
        })
        .def("largest_step", [](Engine& e, int p) { return e.cells(p).solver->largest_step(e.cells(p)); })
        .def("add_wire", &Engine::add_wire, py::call_guard<py::gil_scoped_release>())
        .def("add_input", &Engine::add_input)
        .def("add_probe", [](Engine& e, int p, u64 cell) {
            e.net.probes.push_back({p, cell, {}, e.net.now});
            return e.net.probes.size() - 1;
        })
        .def("remove_probe", [](Engine& e, int i) { e.net.probes.at(i) = {-1, 0, {}, 0}; })
        .def("fire", [](Engine& e, int p, std::vector<u64> cells) {
            Cells& c = e.cells(p);
            if (c.made.empty()) c.made.assign(c.n, 0);
            for (u64 cell : cells) c.made.at(cell) = 1;
        })
        .def("stop_fire", [](Engine& e, int p) { e.cells(p).made.clear(); })
        .def("forget", [](Engine& e, long long until, long long oldest) { e.net.forget(until, oldest); })
        .def_property_readonly("kept_from", [](Engine& e) { return e.net.kept_from; })
        .def("spikes_since", [](Engine& e, int p, long long step) {     // steps and cells, after that step
            const auto& all = e.net.spikes.at(p);
            const auto& until = e.net.spikes_until.at(p);
            const long long first = e.net.kept_from;
            step = std::min(std::max(step, first), e.net.now);
            const u64 begin = until[step - first];
            py::array_t<long long> steps(all.size() - begin), cells(all.size() - begin);
            auto *s = steps.mutable_data(), *c = cells.mutable_data();
            for (long long t = step + 1; t <= e.net.now; ++t)
                for (u64 k = until[t - 1 - first]; k < until[t - first]; ++k) { *s++ = t; *c++ = all[k]; }
            return py::make_tuple(steps, cells);
        })
        .def("outgoing", [](Engine& e, int w, u64 source) {
            Wire& x = e.wire(w);
            std::vector<u64> other;
            for (u64 k = x.start.at(source); k < x.start.at(source + 1); ++k) other.push_back(x.target(k));
            auto from = x.start[source], to = x.start[source + 1];
            return py::make_tuple(arr(other), arr(Row(x.weight.begin() + from, x.weight.begin() + to)),
                                  arr(std::vector<u32>(x.delay.begin() + from, x.delay.begin() + to)));
        })
        .def("incoming", [](Engine& e, int w, u64 target) {
            std::vector<u64> other;
            Row weight;
            std::vector<u32> delay;
            {
                py::gil_scoped_release release;
                Wire& x = e.wire(w);
                for (u64 s = 0; s + 1 < x.start.size(); ++s)
                    for (u64 k = x.start[s]; k < x.start[s + 1]; ++k)
                        if (x.target(k) == target) {
                            other.push_back(s);
                            weight.push_back(x.weight[k]);
                            delay.push_back(x.delay[k]);
                        }
            }
            return py::make_tuple(arr(other), arr(weight), arr(delay));
        })
        .def("run", [](Engine& e, long long steps) { e.net.run(steps); }, py::call_guard<py::gil_scoped_release>())
        .def_property_readonly("now", [](Engine& e) { return e.net.now; })
        .def("save", [](Engine& e) { return e.net.save(); })
        .def("load", [](Engine& e, const State& s) { e.net.load(s); })
        .def("values", [](Engine& e, int p) {
            Cells& c = e.cells(p);
            return py::array_t<double>({std::size_t(c.rows()), c.n}, c.y.data());
        })
        .def("set_values", [](Engine& e, int p, Array<double> y) { e.cells(p).y = vec(y); })
        .def("current", [](Engine& e, int p) {          // synaptic current onto each part
            Cells& c = e.cells(p);
            py::array_t<double> out({std::size_t(1 + c.pieces), c.n});
            std::fill(out.mutable_data(), out.mutable_data() + out.size(), 0.0);
            for (auto& ch : c.channels)
                for (std::size_t i = 0; i < c.n; ++i) out.mutable_data()[ch.part * c.n + i] += ch.a[i];
            return out;
        })
        .def("settings", [](Engine& e, int p, std::vector<Array<double>> rows, std::vector<Array<double>> dendrite) {
            Cells& c = e.cells(p);
            Row* into[] = {&c.leak, &c.capacitance, &c.link_soma, &c.link, &c.rest};
            for (std::size_t k = 0; k < rows.size(); ++k) c.model->settings[k] = vec(rows[k]);
            for (std::size_t k = 0; k < dendrite.size(); ++k) *into[k] = vec(dendrite[k]);
            c.refresh();
        })
        .def("wire", [](Engine& e, int w) {
            Wire& x = e.wire(w);
            std::vector<u64> target(x.weight.size());
            for (u64 k = 0; k < target.size(); ++k) target[k] = x.target(k);
            return py::make_tuple(arr(x.start), arr(target), arr(x.weight), arr(x.delay));
        })
        .def("learn", [](Engine& e,int w,int r,double a,double b,double c,double d,double m,double s,double sb,u64 n){ e.wire(w).learn(r,a,b,c,d,m,s,sb,n); })
        .def("set_wire", &Engine::set_wire)
        .def("restore_wire", [](Engine& e, int w, Array<u64> target, Array<double> weight, Array<u32> delay) {
            Wire& x = e.wire(w);
            for (u64 k = 0; k < x.weight.size(); ++k) {
                if (x.target64.empty()) x.target32[k] = u32(target.data()[k]);
                else x.target64[k] = target.data()[k];
            }
            const u32 reach = x.longest();
            x.weight = vec(weight);
            x.delay = vec(delay);
            x.most = x.delay.empty() ? 0 : *std::max_element(x.delay.begin(), x.delay.end());
            e.net.rebuild_travelling(x, reach);
        })
        .def("input", [](Engine& e, int i) {
            Input& x = e.input(i);
            return py::make_tuple(arr(x.size), arr(x.weight), arr(x.begin), arr(x.end));
        })
        .def("set_input", [](Engine& e, int i, std::vector<u64> keys, Array<double> size, Array<double> weight) {
            Input& x = e.input(i);
            x.keys = keys;
            x.size = vec(size);
            x.weight = vec(weight);
        })
        .def("channels", [](Engine& e, int p) {
            std::vector<std::tuple<int, bool, double>> out;
            for (auto& ch : e.cells(p).channels) out.push_back({ch.part, ch.alpha, ch.tau});
            return out;
        })
        .def("input_trace", [](Engine& e, int p, long long steps) {     // what devices add in each step
            Cells& c = e.cells(p);
            const auto saved = c.channels;
            const auto extra = c.extra;
            const long long now = e.net.now;
            const std::size_t rows = c.channels.size(), parts = 1 + c.pieces;
            py::array_t<double> kicks({std::size_t(steps), rows, c.n}), steady({std::size_t(steps), parts, c.n});
            double *k = kicks.mutable_data(), *s = steady.mutable_data();
            for (long long step = 1; step <= steps; ++step) {
                std::fill(c.extra.begin(), c.extra.end(), 0.0);
                for (auto& ch : c.channels) {
                    std::fill(ch.a.begin(), ch.a.end(), 0.0);
                    std::fill(ch.b.begin(), ch.b.end(), 0.0);
                }
                e.net.now = now + step;
                for (auto& input : e.net.inputs) if (input.population == p) e.net.apply(input);
                for (auto& ch : c.channels) k = std::copy(ch.alpha ? ch.b.begin() : ch.a.begin(),
                                                          ch.alpha ? ch.b.end() : ch.a.end(), k);
                s = std::copy(c.extra.begin(), c.extra.end(), s);
            }
            e.net.now = now;
            c.channels = saved;
            c.extra = extra;
            return py::make_tuple(kicks, steady);
        })
        .def("probe", [](Engine& e, int i) {
            Probe& x = e.net.probes.at(i);
            return py::make_tuple(x.from, arr(x.record));
        });
}
