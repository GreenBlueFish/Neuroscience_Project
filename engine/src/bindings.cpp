// The bridge to Python. It passes arrays and numbers only, and never a file.
#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>
#include "learning/all.hpp"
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
    int moves;                          // and which is the threshold that can be raised, or -1

    PythonModel(py::object object, int count, int refractory, int threshold)
        : self(std::move(object)), waits(refractory), moves(threshold) {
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
    int threshold() const override { return moves; }
    void set_threshold(const Row& to) override {
        Model::set_threshold(to);
        py::gil_scoped_acquire gil;
        self.attr("_set_threshold")(arr(to));
    }
};

// A learning rule written in Python. Every row it sees is a NumPy array.
struct PythonRule : Rule {
    py::object self;
    explicit PythonRule(py::object object) : self(std::move(object)) {}
    ~PythonRule() override { py::gil_scoped_acquire gil; self = py::object(); }

    static py::list rows(const std::vector<double*>& from, std::size_t n) {
        py::list out;
        for (double* row : from) out.append(py::array_t<double>(n, row));
        return out;
    }
    static void copy(py::handle from, std::size_t n, double* to) {
        auto a = Array<double>::ensure(from);
        if (!a || std::size_t(a.size()) != n) throw std::invalid_argument("a learning rule gave back the wrong shape");
        std::copy(a.data(), a.data() + n, to);
    }
    // Gives the rule what is in the batch, and takes back the weights and the memories it may change.
    template <class... More> void call(const char* name, Batch& b, bool of_cells, More... more) {
        py::gil_scoped_acquire gil;
        if (!py::hasattr(self.attr("rule"), name)) return;
        auto row = [&](const double* from) -> py::object {
            return from ? py::object(py::array_t<double>(b.n, from)) : py::object(py::none());
        };
        py::tuple out = self.attr("_ask")(name, row(b.w), row(b.x), row(b.y), rows(b.notes, b.n), rows(b.cell, b.n), more...);
        if (b.w) copy(out[0], b.n, b.w);
        auto& changed = of_cells ? b.cell : b.notes;
        py::list back = out[1];
        for (std::size_t k = 0; k < changed.size(); ++k) copy(back[k], b.n, changed[k]);
    }
    void arrives(Batch& b) override { call("arrives", b, false); }
    void fires(Batch& b) override { call("fires", b, false); }
    void cell_fired(Batch& b) override { call("cell_fired", b, true); }
    void signal(const std::string& name, double value, Batch& b) override { call("signal", b, false, name, value); }
};

struct Engine {
    Network net;
    explicit Engine(double h) : net(h) {}

    Cells& cells(int p) { return *net.populations.at(p); }
    Wire& wire(int w) { return net.wires.at(w); }
    Input& input(int i) { return net.inputs.at(i); }

    int add_population(std::size_t n, py::object model, int variables, int refractory, int threshold,
                       std::vector<Array<double>> settings, std::vector<Array<double>> dendrite, int pieces) {
        auto c = std::make_unique<Cells>();
        c->n = n;
        c->pieces = pieces;
        if (py::isinstance<py::str>(model)) c->model = models().at(model.cast<std::string>())();
        else c->model = std::make_unique<PythonModel>(model, variables, refractory, threshold);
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
        out.short_term = std::move(wire(at).short_term);
        if (out.short_term.on()) out.travelling = std::move(wire(at).travelling);
        wire(at) = std::move(out);
        net.rebuild_travelling(wire(at), reach);
    }

    // Makes a wire learn by this rule, or changes the rule of one that does. What it learned stays.
    void teach(int w, py::object rule, std::vector<double> settings, std::array<double, 3> given,
               std::vector<double> notes, std::vector<double> cell, bool on) {
        Wire& x = wire(w);
        std::unique_ptr<Rule> made;
        if (py::isinstance<py::str>(rule)) {
            made = rules().at(rule.cast<std::string>())();
            made->settings = settings;
            made->prepare();
        } else {
            made = std::make_unique<PythonRule>(rule);
            made->tau_x = given[0]; made->tau_y = given[1]; made->w_max = given[2];
            made->notes = notes; made->cell = cell;
        }
        const bool fresh = !x.learning;
        if (fresh) x.learning = std::make_unique<Learning>();
        x.learning->on = on;
        x.learning->use(std::move(made), x.weight, net.h, net.now);
        if (!fresh) return;
        u64 cells = x.landings.empty() ? 0 : x.landings.back().end;
        x.learning->start(x.weight, cells, [&](u64 k) { return x.target(k); }, net.now);
    }
    Learning& learning(int w) {
        if (!wire(w).learning) throw std::invalid_argument("this wire does not learn");
        return *wire(w).learning;
    }

    void set_pattern(int i, u64 key, long long begin, long long every, std::vector<std::vector<u64>> sets,
                     std::vector<long long> when, bool shuffle, bool at_once, double hit, long long width,
                     double stray_in, double stray_out, long long stray_width) {
        Pattern& p = net.patterns.at(i);
        p.key = key; p.begin = begin; p.every = every; p.sets = std::move(sets); p.when = std::move(when);
        p.shuffle = shuffle; p.at_once = at_once; p.hit = hit; p.width = width;
        p.stray_in = stray_in; p.stray_out = stray_out; p.stray_width = stray_width;
        p.changed();
    }

    void set_wire(int w, py::object weight, py::object delay) {
        Wire& out = wire(w);
        if (!weight.is_none()) {
            out.weight = vec(weight.cast<Array<double>>());
            if (out.learning) out.learning->hold(out.weight);
        }
        if (!delay.is_none()) {
            const u32 reach = out.longest();
            std::vector<u64> source(out.weight.size()), target(out.weight.size());
            for (u64 s = 0; s + 1 < out.start.size(); ++s)
                for (u64 k = out.start[s]; k < out.start[s + 1]; ++k) source[k] = s;
            for (u64 k = 0; k < target.size(); ++k) target[k] = out.target(k);
            out.sort(std::move(source), std::move(target), out.weight, vec(delay.cast<Array<u32>>()),
                     out.start.size() - 1, !out.target64.empty());
            if (auto& learning = out.learning) {        // the connections are in a new order
                learning->start(out.weight, learning->in_start.size() - 1, [&](u64 k) { return out.target(k); }, net.now);
            }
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
    m.def("rules", [] { std::vector<std::string> out; for (auto& s : rules()) out.push_back(s.first); return out; });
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
        .def("teach", &Engine::teach)
        .def("stop_learning", [](Engine& e, int w) { e.wire(w).learning.reset(); })
        .def("learning_on", [](Engine& e, bool on) {
            for (Wire& wire : e.net.wires) if (wire.learning) wire.learning->on = on;
        })
        .def("first_weights", [](Engine& e, int w) { return arr(e.learning(w).first); })
        .def("set_first_weights", [](Engine& e, int w, Array<float> first) {
            if (std::size_t(first.size()) != e.wire(w).weight.size()) throw std::invalid_argument("wrong size");
            e.learning(w).first = vec(first);
        })
        .def("signal", [](Engine& e, const std::string& name, double value) {
            for (Wire& wire : e.net.wires) if (wire.learning) wire.learning->signal(wire.weight, name, value, e.net.now);
        })
        .def("spread_of", [](Engine& e, std::vector<int> wires) {       // mean, then the lower and upper quarter
            py::gil_scoped_release release;
            Row all;
            for (int w : wires) all.insert(all.end(), e.wire(w).weight.begin(), e.wire(w).weight.end());
            std::array<double, 3> out{0, 0, 0};
            if (all.empty()) return out;
            out[0] = std::accumulate(all.begin(), all.end(), 0.0) / double(all.size());
            for (int k : {1, 2}) {
                auto place = all.begin() + (k == 1 ? all.size() / 4 : all.size() - 1 - all.size() / 4);
                std::nth_element(all.begin(), place, all.end());
                out[k] = *place;
            }
            return out;
        })
        .def("counts_of", [](Engine& e, std::vector<int> wires, double top, std::size_t bins) {     // now and at the start
            std::vector<long long> now(bins, 0), first(bins, 0);
            auto place = [&](double v) { return std::min(bins - 1, std::size_t(std::max(0.0, v / top) * double(bins))); };
            for (int w : wires) {
                Wire& x = e.wire(w);
                for (double v : x.weight) ++now[place(v)];
                if (x.learning) for (float v : x.learning->first) ++first[place(v)];
            }
            return py::make_tuple(arr(now), arr(first));
        })
        .def("short_term", [](Engine& e, int w, double U, double recover, double build_up) {    // times in ms
            Wire& x = e.wire(w);
            x.short_term.use(U, recover / e.net.h, build_up / e.net.h, x.start.size() - 1);
        })
        .def("adapt", [](Engine& e, int p, Array<double> by, Array<double> tau) {
            Row fade = vec(tau);
            for (double& x : fade) x = std::exp(-e.net.h / x);
            e.cells(p).adapt(vec(by), fade);
        })
        .def("raised", [](Engine& e, int p) { return arr(e.cells(p).raised); })
        .def("add_pattern", [](Engine& e, std::vector<std::array<u64, 3>> pieces, u64 cells) {
            Pattern p;
            for (auto& x : pieces) p.pieces.push_back({int(x[0]), x[1], x[2]});
            p.cells = cells;
            e.net.patterns.push_back(std::move(p));
            return e.net.patterns.size() - 1;
        })
        .def("set_pattern", &Engine::set_pattern)
        .def("round", [](Engine& e, int i, long long r) {       // which pattern, then the steps and the cells
            auto round = e.net.patterns.at(i).round(r);
            return py::make_tuple(round.set, arr(round.step), arr(round.cell));
        })
        .def("add_probe", [](Engine& e, int p, u64 cell) {
            e.net.probes.push_back({p, cell, {}, e.net.now});
            return e.net.probes.size() - 1;
        })
        .def("remove_probe", [](Engine& e, int i) { e.net.probes.at(i) = {-1, 0, {}, 0}; })
        .def("fire", [](Engine& e, int p, std::vector<u64> cells) {
            for (u64 cell : cells) e.cells(p).make_fire(cell);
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
                                  arr(std::vector<u32>(x.delay.begin() + from, x.delay.begin() + to)),
                                  arr(x.learning ? std::vector<float>(x.learning->first.begin() + from, x.learning->first.begin() + to)
                                                 : std::vector<float>()));
        })
        .def("incoming", [](Engine& e, int w, u64 target) {
            std::vector<u64> other;
            Row weight;
            std::vector<u32> delay;
            std::vector<float> first;
            {
                py::gil_scoped_release release;
                Wire& x = e.wire(w);
                for (u64 s = 0; s + 1 < x.start.size(); ++s)
                    for (u64 k = x.start[s]; k < x.start[s + 1]; ++k)
                        if (x.target(k) == target) {
                            other.push_back(s);
                            weight.push_back(x.weight[k]);
                            delay.push_back(x.delay[k]);
                            if (x.learning) first.push_back(x.learning->first[k]);
                        }
            }
            return py::make_tuple(arr(other), arr(weight), arr(delay), arr(first));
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
            c.new_threshold();
            c.refresh();
        })
        .def("wire", [](Engine& e, int w) {
            Wire& x = e.wire(w);
            std::vector<u64> target(x.weight.size());
            for (u64 k = 0; k < target.size(); ++k) target[k] = x.target(k);
            return py::make_tuple(arr(x.start), arr(target), arr(x.weight), arr(x.delay));
        })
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
