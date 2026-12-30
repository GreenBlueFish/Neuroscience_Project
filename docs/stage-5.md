# Column workbench: stage 5, learning

Dec 29, 2026 · @Rowan

Stage 5 makes connections learn, and proves it on networks small enough to check by hand. Whole columns come later, once this can be trusted.

**Built on Dec 29.** All tests pass on Windows and Linux. All four lessons learn from every tested start, with LIF and with Izhikevich cells, and in a small network every weight agrees with Brian2 to about 12 digits. A whole column still does not learn reliably.

## The stages from here

| Stage | What it adds | Finished when |
| --- | --- | --- |
| **5. Learning** | Connections that learn, short-term change, and watching weights move | Four small networks learn what they must, every time |
| 6. Training runs | Many trials at full speed without the window, on a laptop or a server, starting from and ending with saved weights | A long run gives the same result with and without the window |
| 7. The pattern task | One column learns to tell two patterns apart, scored on a deep layer before and after | L2/3 or L5 clearly beats what it scored before practice |
| 8. Chips and code | Your columns as boxes, a list to pick from, and Python beside the drawing | A column can be reused, changed per copy, and edited from both sides |
| 9. Arrays | Grids of columns wired by one rule, and learning tested across them | Many columns learn something that one cannot |
| Later | Learning from reward, active dendrites, plug-ins, reports to share, and pictures such as MNIST |  |

The text of the earlier stage 5 document is kept with the code, as a first draft for stage 8.

## Your choices

The rest is written as if you said yes to every suggestion.

| Question | My suggestion | Why |
| --- | --- | --- |
| Which learning rules come built in? | Only STDP, with a clear place to add your own in Python or C++ | One rule can be tested thoroughly. You know Oja, BCM and others, and can add them the day this works |
| Should the two helpers below be on when you choose STDP? | Yes, with a tick box for each | Without both, a small group learned the task in only 1 of 15 trials |

**Already decided:** only the starting and the latest weights are kept, and you can save the latest. There is a place for reward and other outside signals, but no reward rule yet.

## What I tried first

I built a trial version of learning before writing this, so that the document promises only what I have seen work.

*Chart: The group only learns with both helpers: 97 to 100% right (My runs on Dec 29, 2026, in a trial version of the engine. 1,000 practice trials, or 600 for Izhikevich, then 100 test trials for each dot)*

Share of patterns told apart, one dot for each random start. Hollow is before practice, filled is after.

Ten cells saw two patterns that share half of their inputs. In each trial a fifth of the spikes went missing and some wrong ones were added. The cells were never told which pattern was which.

- **STDP alone fails here.** Every cell grows strong to everything, so all ten answer both patterns alike.
- **An adaptive threshold** makes a cell that fires a lot harder to fire, so no cell can take over.
- **A cost per spike** takes a little from all of a cell’s inputs each time it fires, so the inputs that did not help fade away.
- **With both,** all ten LIF cells ended up answering one pattern only, split 5 to 5 or 6 to 4. Izhikevich cells did so nearly as cleanly.

**Two checks against fooling myself.** With learning switched off, the scores stayed at 57% to 63%. With two identical patterns they stayed at 45% to 58%.

**The starting weights matter.** I also tried other ones, with LIF cells, two starts each and 600 practice trials:

| Starting weight | How often each cell fired at first | Right after practice |
| --- | --- | --- |
| Half of the one above | Once in 30 to 50 trials | 55% to 64% |
| Three quarters | Once in 6 trials | 76% to 85% |
| The one above | Once in 3 trials | 97% to 100%, with 1,000 trials |
| One and a half times | A little more than every second trial | 95% to 96% |
| Double | In 4 of 5 trials | 62% to 77% |

So a cell has to fire sometimes before it can learn, but not for everything. Firing for roughly every second or third pattern is a good place to start. Cells with a dendrite of two parts, as pyramidal cells have in the app, learned as well: 91% to 100% in six tries.

**Does it last, and does it grow?** I tried this with LIF cells and both helpers, three starts each unless noted:

| What I tried | Right after practice |
| --- | --- |
| 5 patterns, 10 cells | 96% to 100% (guessing gives 20%) |
| 10 patterns, 50 cells, two starts | 95% and 97% (guessing gives 10%) |
| Two patterns, then 30 seconds of rest | 93% to 99% |
| Two patterns, then 600 rounds of random input with learning on | 91% to 97% |
| Two patterns, then 3,000 more practice trials, two starts | 97% and 99% |
| All of one pattern first, then all of the other | 65% to 81% |

The last row is a real weakness. Learning one thing after another works badly, because the second pattern takes over cells that the first one needed. So the lessons mix their patterns.

**A whole column does not learn reliably yet.** This is the biggest open risk, and it belongs to stage 7. On the finished engine, I let the connections from L4 to L2/3 learn in a column with 2,000 cells, with a tenth of the connections, each ten times stronger, and the adaptive threshold.

| Practice trials | Starts | L2/3 before | L2/3 after |
| --- | --- | --- | --- |
| 400 | 5 | 67% on average | 73% on average, from 62% to 80% |
| 1,500 | 3 | 70% on average | 63% on average |

One start got worse even after 400 trials. With 1,500, the cells went quiet: they fired for 28% of the patterns at first and for 8% at the end, and their weights had sunk to about a third. L2/3 cells also fire from background input, and each such spike costs weight without any input having helped. That is the likely reason, and the first thing to work on in stage 7.

## Scope

| In stage 5 | Not in stage 5 |
| --- | --- |
| STDP on any wire between cells, with the two helpers | More built-in rules. You can add your own |
| Short-term change: connections that tire or build up within a burst | A built-in reward rule, and a part on the canvas that sends rewards. The place for them is built in, see Signals from elsewhere |
| Your own learning rules, in Python | Compiling your own C++ rule inside the app. Adding a C++ file to the engine works |
| A Patterns part that sends in the lessons | The readout and a score in the app, stage 7 |
| Watching weights: over time, spread out, and cell by cell. Saving the latest ones and starting from them | Keeping the weights of every past moment. That would take too much memory |
| Networks from 2 cells to about 100 | Making a whole column learn, stage 7 |

Nothing stops you from switching learning on in a large network. It is only not promised to do anything useful yet.

**Done means** all four lessons below learn what they must, from every random start that is tested, with LIF and with Izhikevich cells. With learning switched off, none of them do.

## How a connection learns

*Chart: A connection that helped gets stronger, one that came too late gets weaker (Drawn from the formula in this section)*

Change for one pair of spikes, as a share of the largest weight, before the cost per spike\
Input arrived, then the cell fired\
The cell fired, then input arrived\
time between the two

### The rule

Its full name is pair-based, additive STDP. Each input spike is paired with each output spike, and the size of a change does not depend on the weight. The triplet and multiplicative versions are different rules, which you could add.

Each connection remembers how recently its input arrived, and each cell remembers how recently it fired. Both memories fade with a time constant of 20 ms: about a third is left after 20 ms, and a twentieth after 60 ms.

| When | What happens to the weight | What is remembered |
| --- | --- | --- |
| A spike **arrives** at the connection | It goes down by `a_minus` × `w_max` × y | x goes up by 1 |
| The receiving cell **fires** | It goes up by (`a_plus` × x − `spike_cost`) × `w_max` | y goes up by 1 |
| In between | Nothing | x fades with `tau_plus`, y with `tau_minus` |

A starting weight above the largest one is lowered to it. The weight always stays between 0 and `w_max`. Three details decide the exact numbers:

- **The delay counts.** A spike takes effect when it arrives, not when it was sent.
- **All spikes count,** not only the latest one, because x and y add up.
- **Within one time step** arrivals come first. A spike that arrives in the same step in which the cell fires therefore counts as having helped.

The weight is a size, as everywhere in the app. On a wire from inhibitory cells, stronger therefore means more inhibition. STDP is allowed there, but I only tried it on excitatory wires, and models often use another rule for inhibition.

### The two helpers

- **Cost per spike** is the `spike_cost` above, a setting of the wire. Each time a cell fires, all its connections on that wire lose the same small amount. Only those whose input just arrived earn it back.
- **Adaptive threshold** is a setting of the group, not of the wire. Each spike raises the cell’s threshold by `step`, and it sinks back with the time constant `tau`.

### Starting values

| Setting | Start | Where it comes from |
| --- | --- | --- |
| `a_plus`, `a_minus` | 0.01 and 0.0105 | My choice. Weakening is slightly larger, which limits how much random input strengthens |
| `tau_plus`, `tau_minus` | 20 ms each | Usual values in models |
| `w_max` | Twice the starting mean of the wire | My choice. Three times the mean also worked |
| `spike_cost` | 0.003 | Used in my trials. 0.002 and 0.005 also worked, with 81% to 95% right after 300 practice trials |
| Threshold `step`, `tau` | 1 mV, 5,000 ms | Worked in all my trials |

All of them can be changed, also during a run. None are measured in real cells, and the settings panel marks them as estimates.

### Your own rule

A rule is a small class in the folder you already use for your own neuron models. Every method gets arrays with one value for each connection that is affected.

```python
class Mine:
    settings = {"rate": 0.01, "w_max": 1000}

    def arrives(self, w, x, y, s):          # a spike reached these connections
        return w - s.rate * s.w_max * y

    def fires(self, w, x, y, s):            # the receiving cell fired
        return w + s.rate * s.w_max * x
```

The engine keeps x and y, and holds the weight in its bounds. In both methods, x and y are the values just before this spike. Oja’s rule fits as it is. BCM also needs a sliding threshold for each cell. For that, a rule can name memories for each cell and add a method cell\_fired, which is called once for every cell that fires. As with neuron models, the code is only ever read from the folder you chose.

### Signals from elsewhere

Some kinds of learning need news from outside the connection, such as a reward. No such rule is built in stage 5, but the place for one is, so that adding it later changes nothing else.

Reward learning usually works in two steps. STDP does not change the weight at once, but leaves a fading note at the connection of what it would have changed. When a reward arrives, perhaps a second later, it turns the notes that are left into real changes.

For that, a rule needs three things that plain STDP does not:

| What the engine offers | What a reward rule uses it for |
| --- | --- |
| Extra memories for each connection, which fade at a speed the rule sets | The note |
| Signals with a name and a value, sent to the whole network | The reward |
| A third call, for when a signal comes in | Turning notes into changes |

```python
class Rewarded:
    settings = {"rate": 0.01, "w_max": 1000, "tau_note": 1000}
    memories = {"note": "tau_note"}         # one for each connection, fading
    signals = ["reward"]

    def arrives(self, w, x, y, s, m):
        m.note -= y
        return w

    def fires(self, w, x, y, s, m):
        m.note += x
        return w

    def signal(self, name, value, w, s, m):
        return w + s.rate * s.w_max * value * m.note
```

In stage 5 a signal is sent from Python, with `net.signal("reward", 1)`. The file format reserves the name `signals` for a later part on the canvas that sends them. C++ rules get the same three things.

A rule that asks for none of this costs nothing extra, in time or in memory.

## Short-term change

A real connection also changes within a burst, and forgets it within a second. This is separate from learning and can be on without it.

- **Tiring:** each spike uses up part of a supply, so the next one is weaker until the supply is back.
- **Building up:** each spike makes the next one release more, so a burst grows.

Each source cell has a supply R and a release u. At a spike:

1. Since the last spike, R has recovered towards 1 with `tau_recover`, and u has faded towards 0 with `tau_facilitate`.
2. u rises by `U` × (1 − u). Without building up, u is simply `U`.
3. The spike has the size weight × u × R ÷ `U`.
4. R drops by u × R.

This is the model of Tsodyks and Markram. Dividing by `U` is my addition: the first spike after a rest then has exactly the weight you set, so switching this on does not weaken a network that was tuned without it.

With the format’s example values, `U` of 0.5 and 800 ms to recover, a second spike 20 ms later has 51% of the first one’s size.

## In the app

### Switching it on

Select a wire, open **Learning** in its settings and choose STDP. The curve from this document is drawn there with your own numbers, and moves as you change them. A tick box switches the adaptive threshold on for the group the wire goes to.

A wire that learns already carries a small square on the canvas.

**The Learning switch** sits in the run bar beside Calm. Switching it off freezes every weight where it is and lets the network run on. This is how you test what was learned without changing it. The adaptive threshold keeps working, because it belongs to the cells and not to the weights.

### Watching weights

- **Over time:** right-click a wire and choose **Watch its weights**. A row joins the chart at the bottom, with the mean as a line and a band around the middle half of the weights. It is noted every 100 ms, which takes almost no memory. It works like a probe: open it in its own window, and it lasts until you close the drawing.
- **Spread out:** the settings of a learning wire show a small chart of how many connections have which weight, now and at the start.
- **Cell by cell:** in Cells, the lines of a ringed cell already get thicker with their weight. They now follow the run, and blue or red says whether each one has grown or shrunk since the start.

### Do the cells fire enough to learn?

The settings of a learning wire show one line about the group it goes to, for example “Each cell fired for 33% of the patterns at the start: good for learning”. It is there because the starting weights decide so much.

| At the start, a cell fires for | The line says |
| --- | --- |
| Less than 25% of the patterns | Too little. Most cells have nothing to learn from. Try larger weights |
| 25% to 60% | Good for learning |
| More than 60% | Too much. Cells grow strong to everything. Try smaller weights |

- **What is counted:** the share of patterns for which a cell fires at least once, averaged over the group. It also says how many cells never fired.
- **When:** over the first 50 patterns after the weights last started over. Later a cell should fire for fewer patterns, because it has become picky, so the later share is shown without a judgement.
- **Both limits are settings of the wire.** They come from my trials with LIF cells and two patterns, and other tasks may need others.
- **Without a Patterns part** there is nothing to take a share of. The line then only gives spikes per second.

It is advice only, and never stops or changes anything.

### What happens to learned weights

| You do this | The learned weights |
| --- | --- |
| Pause, step, change the speed, switch Learning off | Stay |
| Change a learning setting, or anything else that stage 4 uses from the next step on, such as neuron settings, delays and other weights | Stay |
| Change the weight of the learning wire itself | That wire starts again from the new weight |
| Drag back in time | Stay as they are now. Spikes, voltages and the adaptive threshold go back |
| Start over, or change anything that starts the run over: adding or removing a group or wire, the number of cells, the chance of connecting, the seed, calm | Go back to the starting weights, or to your saved ones if you choose that |
| Close the drawing | Are lost, unless you saved them. The app asks first if there is something to save |

The drawing itself always keeps the starting weights. Practice never changes your file.

### Only two sets of weights

The app knows the starting weights and the latest weights, and nothing in between. Saving them for every past moment would take far too much memory.

- **Looking back changes nothing.** You see the spikes and voltages of that moment. The weights shown are the latest ones, and the app says so.
- **Running on from the past** uses the latest weights. The network then does not do what it did the first time, because it has learned since. The recent traces x and y start at zero, and so do a rule’s own memories.
- **How far back:** you can run on from any saved moment, which is the last second at the present settings, in steps of 10 ms. Older spikes can still be looked at. Without learning, the app can run on from older moments too, by replaying from the start. With learning it does not, because a replay would need the weights of that time.
- **Save weights,** beside Start over, writes the latest weights to a file next to the drawing, such as `my-column.weights.npz`. Saving again replaces it.
- **Start over from saved weights** is a second choice on the Start over button. They only fit the exact same connections. After a change of the groups, wires, number of cells, chance of connecting or seed, the app says that they no longer fit and uses the starting weights.

To start over, the same seed draws the starting weights again. A rounded copy of them is kept to compare with. After starting over from saved weights, those count as the start wherever the app compares now with the start.

## Four small lessons

Each lesson is an example file you can open and run. Together they go from one connection that can be worked out by hand to a group that sorts patterns by itself. The numbers in the third column are from my trial version.

| Lesson | What goes in | What came out in my trials | Must hold in the tests |
| --- | --- | --- | --- |
| `learn-1-pair` | Two cells and one connection, each firing at chosen moments | The weight matched a sum by hand. In the example it grows from 50 to 66.3149 pA over 20 spikes of each cell | The same number as by hand, to 9 digits |
| `learn-2-together` | 100 inputs onto one cell. Half of them often fire together, the rest at random | After 60 seconds, the first half reached the largest weight. The rest ended at 35% to 53% of it | First half above 95% of `w_max`, the rest below 65% |
| `learn-3-order` | 100 inputs that fire one after another over 20 ms, again and again | After 200 rounds, the first 20 inputs were strong and the last 20 at zero. With the order mixed up, all stayed about equally strong | First 20 inputs above 80% of w\_max, last 20 below 10% |
| `learn-4-patterns` | Two patterns that share half their inputs, onto ten cells with one inhibitory cell | From 58–70% right to 97–100% | At least 90% from five starts, for LIF and for Izhikevich |

**Each one has a twin that must not learn.** The same input in a mixed order, two identical patterns, or learning switched off. If a twin improves as well, something is wrong with the test or the code.

**Why lesson 3 looks at the connections.** The usual sign of learning an order is that the cell fires earlier. In my trials Izhikevich cells also fired earlier when the order was mixed up, only because all their inputs had grown. So firing earlier proves nothing by itself, and the test does not use it.

In lesson 4, the score is worked out by the test, by looking at which cells answer. In the app you see it directly: at first all ten cells flash for every pattern, and later each flashes for one of them only.

### The Patterns part

Lessons 2 to 4 need input that the present stimulator cannot give, so a new device joins the list. It points at a group and makes chosen cells of it fire, as Send pulse does.

| Kind | What it does | Settings |
| --- | --- | --- |
| Together | Some cells often fire at the same moment, the rest at random | How many cells, how reliably, one round every so many ms. Every cell fires equally often |
| In order | One cell after another | How long it takes, one round every so many ms, and whether the order is mixed up |
| Patterns | One of several sets of cells, picked at random | How many patterns, cells in each, how much they share, spikes missing, wrong spikes, over how many ms the spikes are spread, one round every so many ms |

It has its own seed, so the same file always gives the same lesson. Stage 7 uses the same part.

## How it is built

Learning goes into the C++ engine, because every arriving spike and every firing cell touches weights.

```text
engine/src/
  learning/        one small file for each rule, and the slot for your own
  network.hpp      three places where a rule is called: on arrival, on firing, on a signal
workbench/
  weights.py       what is shown about weights. No window code
examples/
  learn-1-pair.col.json  and the three others
```

| Choice | Decision | Reason |
| --- | --- | --- |
| When a weight is worked out | Only when a spike arrives or a cell fires | Nothing happens in between, so nothing is computed |
| Where the memories live | One for each connection, one for each cell | Delays differ between connections, so each needs its own |
| Adaptive threshold | A setting of the group that moves the threshold of any model that has one | The same code serves LIF, Izhikevich and your own models |
| Wires that do not learn | Run the same code as today | A network without learning gives exactly the same spikes and speed |

### What it costs

Measured on one computer, for a calmed 2,000-cell column with 7.8 million connections:

| Learning on | Connections that learn | Time for one second of activity |
| --- | --- | --- |
| None | 0 | 1.1 s |
| L4 to L2/3 | 0.5 million | 1.3 s |
| All wires between excitatory cells | 4.1 million | 2.8 s |

Each connection that learns needs about 28 bytes more memory, on top of 16 today.

### Tidying first

`canvas.py`, `window.py` and `inspector.py` have each grown past 1,000 lines. Before anything new goes in, they are split by what they do, so that you can read them. Nothing in the app changes.

### Additions to the file format

- **`spike_cost`** joins the STDP settings. A file without it means 0. So do the two limits for how often cells should fire.
- **`adaptive_threshold`** joins the settings of a group.
- **`patterns`** joins the devices, and the name “signals” is reserved for later.

Older files open and run as before. This becomes engine 0.3.0, so **you will publish and install it once,** about 3 minutes, with commands I give you.

## Requirements

### 1. The rule

- 1.1 A weight SHALL change exactly as the table in this document says, and only then.
- 1.2 A weight SHALL never leave the range from 0 to `w_max`.
- 1.3 WHILE the Learning switch is off, no weight SHALL change.
- 1.4 A network without learning wires SHALL give exactly the same spikes as before stage 5.
- 1.5 The same file and seed SHALL give the same weights after the same time, at any speed and with any pauses.
- 1.6 Learning SHALL work on every kind of wire between cells, with any delay and landing place, also in split layers and through pins.
- 1.7 A rule written in Python SHALL be possible on any wire, and its code SHALL only be read from the folder the user chose.
- 1.8 A rule SHALL be able to keep extra memories for each connection and each cell, and to react to a named signal, without a change to the rest of the engine. A small reward rule, used only in the tests, SHALL prove it in Python and in C++.

### 2. Helpers and short-term change

- 2.1 The adaptive threshold SHALL work with LIF, Izhikevich and any Python model that has a threshold.
- 2.2 Each helper SHALL be possible to switch off by itself.
- 2.3 The first spike after a long rest SHALL arrive with the weight that is set.
- 2.4 Short-term change SHALL work with learning on the same wire, and without it.

### 3. In the app

- 3.1 The user SHALL be able to change every learning setting during a run, without losing what was learned.
- 3.2 The app SHALL show the weights of a wire over time, how they are spread out, and those of one cell.
- 3.3 WHEN the user goes back in time, the weights SHALL stay the latest ones, and looking back SHALL never change them. The app SHALL keep no past weights.
- 3.4 The drawing and its file SHALL keep the starting weights.
- 3.5 WHEN a run is repeated, every weight SHALL end the same. IF that run went on from a past moment while learning, or started from saved weights that were replaced since, THEN the app SHALL say that it cannot be repeated exactly.
- 3.6 The app SHALL NOT limit or warn about how many connections learn.
- 3.7 The user SHALL be able to save the latest weights, and to start over from them or from the starting weights.
- 3.8 The app SHALL show how often the cells behind a learning wire fire, and whether that is too little, good or too much. The user SHALL be able to change both limits.

### 4. The lessons

- 4.1 Each lesson SHALL meet its row in the table, from every tested start.
- 4.2 Each twin SHALL fail to learn.
- 4.3 The lessons SHALL be example files that open and run in the app.

## Tests

All of these run on Windows and Linux on GitHub.

| Test | Passes when |
| --- | --- |
| By hand | Hundreds of random spike times on one connection give the same weight as the formula worked out separately in Python |
| Against Brian2 | A small network with learning gives the same spikes in Brian2, and the same weights |
| Your own rule | STDP written as a Python rule gives the same weights as the built-in one |
| Short-term | Bursts of spikes give the sizes worked out by hand, for tiring, for building up and for both |
| Nothing else changed | Every example without learning gives the same spikes as with engine 0.2.0 |
| Lessons | All four, from five starts, for LIF and Izhikevich. The numbers are set before the test is run and are not adjusted to make it pass |
| Twins | None of the twins learns, with a limit for each that is set before the test is run |
| Going back | Random jumps to look back leave every weight as it was. Running on from the past starts with the latest weights. Saved weights come back exactly, and are refused when the connections differ |
| Changes in a run | Each change in the table about learned weights does what its row says. In lesson 4 with LIF cells, the line about firing says good, too little at half the weights and too much at double |
| Pictures | The curve, the weight row and the spread are drawn to images, and I look at each one |
| Reward slot | With the test-only reward rule, weights match a sum by hand. Without a reward, none of them change |

**What the lessons cannot prove.** They show that the rule is right and that small groups can use it. They do not show that a whole column will learn. My tries at that did not work reliably, and stage 7 is where it has to be solved.

## Tasks

1. Split the three long files.
2. STDP in the engine, checked by hand and against Brian2. *Requirement 1*
3. The cost per spike and the adaptive threshold. *Requirement 2*
4. Short-term change. *Requirement 2*
5. The Patterns part and the four lessons with their twins. Then the column trial again, on the real engine, so that you hear early how far away stage 7 is. *Requirement 4*
6. Rules written in Python, and the slot for signals such as a reward. *Requirement 1*
7. Going back in time, saving weights, repeating a run and changes during a run. *Requirement 3*
8. The settings, the Learning switch, the three ways to watch weights and the line about firing. *Requirement 3*
9. All tests on both systems, then the pictures.

Tasks 2 to 5 come before anything you can see, on purpose. If the lessons do not work, nothing after them matters.

**What you need to do:** publish and install engine 0.3.0. The commands are in the to-do list.

## Sources

- [Song, Miller and Abbott 2000](https://www.dam.brown.edu/people/elie/NEUR_1680_2012/Song_Miller_Abbott_2000.pdf): STDP makes inputs compete, and inputs that come early or together win. Lessons 2 and 3 test this. I read excerpts only
- [Diehl and Cook 2015](https://pmc.ncbi.nlm.nih.gov/articles/PMC4522567): learning digits with STDP, inhibition and an adaptive threshold. One of its rules has the same form as ours, with its x\_tar in the place of the cost per spike. Read by an automated tool, not by eye
- [The Tsodyks synapse in NESTML](https://nestml.readthedocs.io/en/latest/models_library/tsodyks_synapse.html): short-term change, with the usual values of `U` = 0.5 and 800 ms
- [Design report](https://claude.ai/artifact/A3BS19TmJuvAMttVFThhvk), [stage 2 spec](https://claude.ai/artifact/NVxJp3RLdeeXLN5HJ219Zv) and [stage 4 spec](https://claude.ai/artifact/C91pLTbnCcQoqWENhWfQ4o)
- Every other number is from my own runs on Dec 29, 2026
