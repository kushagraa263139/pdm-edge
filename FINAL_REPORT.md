# PdM Edge: Final Report

An edge system that listens to a pump bearing's vibration and spots a developing defect while it is still small. It then raises one well-managed alarm, and a software agent investigates it and drafts a maintenance recommendation. Engineers keep every real decision.

- **Asset:** PUMP_01 feedwater pump, bearing SKF 7328 BCBM.
- **Data:** SCA Bearing Dataset v2, Case 4 (historical replay).
- **Runs on:** one laptop CPU, offline.

| Result | Value |
|---|---|
| Fault recordings detected | **18 / 18** |
| Healthy days wrongly flagged | **3 / 86** (single recordings; no alarm opened) |
| Alarms opened | **1**, on 6 Jan 2022, at the start of the fault period |
| Automated tests | **56**, all passing |

---

## 1. The problem

Bearings fail gradually. A tiny crack on a raceway starts as a faint click each time a ball rolls over it, and it grows over weeks until the bearing seizes. If you catch it early, the plant can plan a repair instead of suffering an unplanned shutdown. There are two difficulties:
- The early signal is buried in normal machine noise.
- False alarms quickly teach operators to ignore the system.

The project solves three parts of this:
1. **Detect** the defect reliably from vibration.
2. **Manage** the result as an alarm that behaves the way plant operators expect.
3. **Investigate** it automatically, so the engineer gets evidence and a recommendation, not a raw number.

---

## 2. Architecture

```mermaid
flowchart LR
  subgraph PLANT["Plant side (simulated)"]
    SIM["Replay simulator<br/>107 real recordings"] -->|2 s vibration| SRV["OPC UA server<br/>waveform + sequence lock<br/>no labels"]
  end
  subgraph EDGE["Edge runtime - one Python process"]
    CLI["OPC UA client<br/>atomic snapshot, reconnect"] --> VAL["Signal validation<br/>length, rate, NaN, flat-line"]
    VAL --> PRI["Envelope health model<br/>PRIMARY - decides alarms"]
    VAL -.same signal.-> SHD["Isolation Forest<br/>SHADOW - watch only"]
    PRI -->|score| ALM["Alarm manager<br/>2-of-3 open, 5 normals resolve"]
    ALM -->|opened / escalated| AGT["Maintenance agent<br/>13 read-only tools + self-check"]
    PRI --> DB[("SQLite<br/>append-only audit")]
    SHD --> DB
    ALM --> DB
    DB -.read only.-> AGT
    KB[("Knowledge base<br/>10 docs, BM25")] -.-> AGT
  end
  subgraph UI["People and interface"]
    API["FastAPI backend<br/>REST + live stream"] --> DASH["React dashboard<br/>7 sections"]
    DASH --> ENG(["Engineer"])
    ENG -->|signed actions| DASH
    DASH -->|actions| API
    API --> GOV["Governance services<br/>alarms, baselines, models"]
  end
  SRV -->|opc.tcp| CLI
  DB --> API
  GOV --> DB
```

The same diagram as plain text:

```
 PLANT SIDE (simulated)        EDGE RUNTIME (one Python process)                  PEOPLE & INTERFACE
 ┌────────────────────┐       ┌───────────────────────────────────────────┐      ┌──────────────────────┐
 │ Replay simulator   │       │  OPC UA client                            │      │  ENGINEER            │
 │ 107 real recordings│       │  (atomic snapshot, auto-reconnect)        │      │  acknowledges ·      │
 └─────────┬──────────┘       │        │                                  │      │  approves · decides  │
           │ 2 s vibration    │        ▼                                  │      └───▲──────────┬───────┘
 ┌─────────▼──────────┐opc.tcp│  Signal validation ──── same signal ──┐   │          │ data     │ actions
 │ OPC UA server      ├──────►│  (length, rate, NaN, flat-line)       │   │      ┌───┴──────────▼───────┐
 │ waveform + sequence│       │        │                              ▼   │      │  React dashboard     │
 │ lock (no labels)   │       │        ▼                  Isolation Forest │      │  7 sections, signed  │
 └────────────────────┘       │  ENVELOPE HEALTH MODEL    SHADOW (watch   │      └───▲──────────┬───────┘
                              │  PRIMARY (decides alarms) only)           │          │ data     │ actions
                              │        │ score                │           │      ┌───┴──────────▼───────┐
                              │        ▼                      ▼           │      │  FastAPI backend     │
                              │  Alarm manager ──────────► SQLite DB ─────┼─────►│  REST + live stream  │
                              │  (2-of-3 open,             (WAL, append-  │      └──────────┬───────────┘
                              │   5 normals resolve)        only audit)   │                 │ actions
                              │        │ opened/escalated     ┆           │      ┌──────────▼───────────┐
                              │        ▼                      ┆ read only │      │ Governance services  │
                              │  Maintenance agent ◄┄┄┄┄┄┄┄┄┄┄┘           │      │ rules: alarms,       │
                              │  13 read-only tools ◄┄┄ Knowledge base    │◄─────┤ baselines, models    │
                              │  + self-check           10 docs, BM25     │      └──────────────────────┘
                              └───────────────────────────────────────────┘
   ┄┄ = read-only access      No arrow leads to the pump: the system never controls equipment.
```

The simulator and the OPC UA server stand in for a real sensor and PLC. The dataset's ground-truth labels never cross the OPC UA link, so the models and the agent cannot see them.

### One recording's journey
1. **Publish:** the simulator writes the next 2 s recording (16,384 samples at 8,192 Hz, plus shaft speed) to the OPC UA server as one block.
2. **Collect:** the edge client sees the new sequence number and reads the whole block in one go, so it never mixes old and new samples.
3. **Check:** validation rejects broken data: wrong length or rate, NaN values, a flat-lined sensor, or zero speed. Bad data is stored as invalid and never scored.
4. **Score:** the envelope model turns the signal into one health score, compared against a threshold of 3.86. The Isolation Forest also scores it, for comparison only.
5. **Decide:** the alarm manager looks at the last 3 scores. If 2 of 3 are above the threshold, it opens an alarm. A rising score escalates it.
6. **Investigate:** every alarm change wakes the agent. It gathers evidence, looks up maintenance guidance, drafts a recommendation and checks its own draft.
7. **Show:** everything is saved to SQLite and pushed to the dashboard within about 0.1 s.
8. **Decide (human):** an engineer acknowledges the alarm, then accepts, rejects or asks the agent to revise its recommendation. Every action is signed and kept permanently.

---

## 3. Technologies: what, why, how

The guiding rule was to use the smallest tool that does the job on one edge computer with no internet. So there is no message broker, no microservices, no cloud database and no vector database.

### Data and plant connection
| Tech | What | Why | How |
|---|---|---|---|
| **SCA Bearing Dataset v2, Case 4** | Real pump-bearing vibration: a healthy training set plus 107 daily test recordings (Sep 2021 to Jan 2022) that end in an inner-race fault. | Real plant data with a documented run to failure, and its licence allows use. Paderborn is on hold until the authors give permission. | Training data defines "healthy". Test data is replayed in time order as if it were live. Labels are used only to score the evaluation. |
| **OPC UA** (`asyncua`) | The standard industrial protocol that PLCs and sensors use to publish values. | A real plant would deliver data this way, so the edge code won't change for a real sensor. Modbus wasn't needed. | The pump is an OPC UA object. The waveform is sent as one binary block. A sequence counter is odd while writing and even when done, so a half-written recording is never read. |

### Signal processing and ML
| Tech | What | Why | How |
|---|---|---|---|
| **Python 3.12** | The backend language. | It has the best libraries for signal processing, ML and OPC UA, and runs on small industrial PCs. | One process runs the pipeline, the agent and the web server. |
| **NumPy + SciPy** | Fast array maths and signal-processing functions. | Compiled code analyses one recording in tens of milliseconds on a CPU, so no GPU is needed. | Butterworth band-pass filters, the Hilbert transform, FFT spectra and robust statistics. |
| **scikit-learn + joblib** | An ML library, plus model saving. | The original prototype's Isolation Forest was built with it, and it is kept as a benchmark. | Loads the old model and scores every recording in shadow mode. |

### Backend and storage
| Tech | What | Why | How |
|---|---|---|---|
| **FastAPI + uvicorn** | A Python web API framework and the server that runs it. | It is async like OPC UA, so both share one event loop. It also validates requests automatically. | About 30 endpoints: read data, acknowledge alarms, decide recommendations, approve baselines, control the replay. Rule violations return clear 409 errors. |
| **Pydantic** | Typed data models that validate themselves. | Settings, requests and recommendations must have exactly the right fields. | Reads `.env`. A recommendation with an invalid priority or missing evidence is rejected before it is saved. |
| **Server-Sent Events (SSE)** | The server pushes live updates over one open connection. | The dashboard only needs one-way updates. SSE gives automatic reconnection with no broker. | `/api/stream` sends events such as "recording processed" and "alarm changed", and only the affected panels refresh. |
| **asyncio + worker threads** | Doing several things at once. | Network handling must stay responsive while CPU-heavy work runs. | The event loop handles OPC UA and HTTP. One thread scores recordings and one runs the agent queue. |
| **SQLite (WAL mode)** | A complete database in a single file, with no server. | One site and one writer. It is reliable and needs no administration, and WAL lets the dashboard read while the pipeline writes. | Stores recordings, scores, alarms, agent traces, recommendations and approvals. Database triggers block changes or deletions in the audit tables. |
| **SHA-256** | A fingerprint that changes completely if a file changes. | Baselines define what "healthy" means, so silent edits must be caught. | Checked every time a baseline loads. Waveforms are also fingerprinted to prove nothing changed in transit. |

### Dashboard
| Tech | What | Why | How |
|---|---|---|---|
| **React 18 + TypeScript** | A component-based UI with type checking. | The 10 views share many parts, and the types catch mistakes early. | Overview, Live, ML, Alarms, Agent, Governance and System pages, plus detail pages, linked with React Router. |
| **Vite** | A build tool. | Its output is plain static files, so no Node.js is needed on the plant PC. | `npm run build` writes `frontend/dist`, which FastAPI serves. |
| **Tailwind CSS** | Utility classes plus shared design tokens. | A consistent dark industrial look without a generic admin template. | Colours for good, warning and critical, plus spacing and type, are defined once. |
| **Apache ECharts** | A charting library. | It draws 16k-point waveforms and spectra smoothly, with threshold lines. | Score trend, waveform, envelope spectrum with fault markers, and model comparison. |
| **Bundled fonts and icons** | `@fontsource` fonts and Lucide icons packaged into the build. | Plant networks are often offline. | The dashboard loads nothing from the internet. |

### Quality and delivery
| Tech | What | Why | How |
|---|---|---|---|
| **pytest, pytest-asyncio, httpx** | A test framework, its async support, and an HTTP client. | A claim is made only if a test actually ran. | 56 tests, including a full end-to-end run: all 107 recordings over real OPC UA, every human workflow, and failure cases, on a throwaway database. |
| **Headless Chrome** | Chrome running without a window, used for screenshots. | To see the real rendered dashboard. | All 10 views were checked, and layout bugs were fixed. |
| **Git** | Version control. | The ML method had to be frozen before the test data was used, and Git proves that order. | Every stage was committed. Old code was moved to `experiments/`, not deleted. |
| **Gemini / OpenAI** (optional, off) | External LLMs for nicer recommendation wording. | They send data off site, so they are opt-in only. | They need 3 settings: the enable flag, a provider and a key. Their draft must pass the same checker as the offline one, or it is replaced. |

---

## 4. Algorithms, explained simply

### Envelope analysis at bearing fault frequencies (primary detector)
- **What:** a classic vibration method. It looks for a click that repeats at exactly the rhythm a specific defect would produce.
- **Analogy:** imagine a cracked bell tapped by a passing train of balls. Each tap makes it ring briefly. In a noisy room you can't hear a single tap, but if you track how *loud* the ringing is, that loudness pulses in a perfect rhythm. The rhythm tells you which part is damaged.
- **Why:** the balls hit an inner-race defect **7.06 times per shaft revolution**. At 1,100 rpm that is about **129 hits per second**. The other parts have their own rhythms: outer race 4.94×, ball 2.1×, cage 0.41×. These come from the bearing's geometry, so the detector knows what to look for without ever seeing a fault example.
- **How:**
  ```
  raw vibration → band-pass filter (7 fixed bands, 250 Hz–3.9 kHz, keeps the "ringing")
   → envelope (Hilbert transform = loudness of the ringing)
   → spectrum (FFT = which rhythms are in that loudness)
   → peak height at 1×, 2×, 3× each fault rhythm vs nearby background = SNR
  ```
  The rhythms are calculated from each recording's measured speed, so the method works at any speed ("order-normalised"). The bands were fixed in advance to cover the whole spectrum; none was chosen by looking at fault data.

### Robust z-score against the bearing's own healthy baseline
- **What:** how unusual today's value is compared with *this* bearing's normal behaviour.
- **Analogy:** a doctor compares your temperature with *your* normal, not with everyone's. Using the median and the typical spread (MAD) means a few odd days in the reference can't distort it.
- ```
  z     = (log SNR − healthy median) / (1.4826 × MAD)
  score = max over inner/outer/ball (max over 7 bands)
  ```
  The fault type with the highest value is the suggested cause.

### Out-of-fold threshold (healthy data only)
- **What:** the alarm threshold, **3.86**, is the level that only 1 % of honest healthy scores exceed.
- **Analogy:** you can't mark your own exam.
  - Split the healthy training data into 5 time blocks.
  - Score each block against a baseline built from the other 4, so every score is "unseen".
  - Take the 99th percentile of those scores as the threshold.
- **Why:** it aims for about one false flag per hundred healthy recordings and uses **no fault data at all**. The whole method was frozen in Git before the test set was scored.

### Isolation Forest (shadow benchmark)
- **What:** it finds outliers by cutting the data at random; unusual points get separated in very few cuts.
- **Analogy:** in "20 questions", an ordinary item takes many questions, while a strange one is identified in two or three.
- **Why it was demoted:** it was the original model, with 4 features (RMS, kurtosis, crest factor, peak-to-peak) and 300 trees. Those features shift when a bearing is replaced, so it raised 26 false flags. It now runs alongside the primary model as a benchmark, with no say over alarms.

### Alarm persistence and lifecycle
- **Analogy:** a smoke detector that wants two puffs out of three before it sounds, and stays on until the air has been clear for a while.
- ```
  normal ─(2 of 3 high)→ OPEN ─(engineer)→ ACKNOWLEDGED ─(5 normals in a row)→ RESOLVED ─(engineer + reason)→ CLOSED
  ```
- Severity rises at about 1.5× and 2.5× the threshold, and each rise needs a new acknowledgement.
- A relapse reopens the *same* alarm, so there are no duplicates.
- Invalid data neither counts nor clears an alarm. 3 invalid recordings in a row open a separate sensor-quality alarm.

### Baseline and model governance
- **Why:** an automatic re-baseline could quietly learn a damaged bearing as "normal" and hide the fault.
- **How:** a new baseline needs all of the following:
  - maintenance verified by a second person;
  - at least 30 healthy recordings after the maintenance;
  - a quality check showing no more than 5 % false flags;
  - approval by someone other than the proposer.

  Old versions are kept for rollback. A model becomes primary only if its validation report passes.

### BM25 knowledge search (agent)
- **What:** the ranking formula behind classic search engines.
- **Analogy:** a librarian who favours documents that use your rare words often, without letting long documents win just by being long.
- **How:** it searches 10 curated maintenance documents. Words are lightly stemmed ("bearings" becomes "bearing") and common words are ignored. Small, exact and offline, so no vector database is needed.

### Tool-using investigation with a self-check (agent)
```
gather → analyse → widen if unsure → look up guidance → draft → verify → escalate if needed → new version
```
- It uses 13 **read-only** tools: alarm context, score trend, envelope evidence, model comparison, maintenance history and others.
- The verifier rejects a draft if:
  - its priority is below the alarm severity;
  - its numbers don't match the tool outputs;
  - it states a guess as fact.
- Confidence is capped at MEDIUM when fewer than 3 recordings are abnormal.
- If an engineer asks for a revision, the agent reinvestigates using their comment.
- Every step is visible on the dashboard.

---

## 5. Results (SCA Case 4)

The evaluation was run once, under a protocol frozen in advance. The test data is independent of training but was looked at during early exploration. It is therefore a "training-independent evaluation", not a fully blind test.

| Detector | Faults caught | Missed | False flags (of 86 healthy) | Alarm behaviour |
|---|---|---|---|---|
| **Envelope model** (primary) | **18** | **0** | **3** | One alarm, at fault onset; no false alarm episodes |
| Isolation Forest (shadow) | 15 | 3 | 26 | As primary, its alarm opened on the first healthy day and never closed |

- **The margin is thin:** the highest healthy score was 4.65 and the lowest fault score was 4.91.
- **One fault on one bearing:** the method works on this episode, but that doesn't prove it works on other machines.
- **The live pipeline matches:** the OPC UA scores equal the offline evaluation within 0.0005 for all 107 recordings.

---

## 6. Who is allowed to do what

| Agent, on its own | Engineers only | Nobody, through this system |
|---|---|---|
| Investigate with read-only tools | Acknowledge and close alarms | Control pumps, motors or PLCs |
| Write new recommendation versions | Accept or reject recommendations | Lower an alarm's severity |
| Escalate uncertain cases | Verify maintenance (a second person) | Edit or delete audit records |
| Mark accepted work completed after an engineer verifies it | Approve baselines, promote or roll back models | Send data off site (unless explicitly enabled) |

---

## 7. Limitations

- **Generalisation:** only one fault episode was available. Paderborn data (awaiting permission) or site data is needed.
- **Alarm settings** (2-of-3, 5 normals, severity bands) are reasoned choices that haven't been validated against field data.
- **No security yet:** no logins (names are self-declared), no OPC UA certificates, no TLS.
- **No buffering:** OPC UA exposes only the latest value, so an edge process that is offline misses recordings.
- **Untestable here:**
  - real sensors and PLCs;
  - edge hardware performance;
  - re-baselining after a real bearing change;
  - real LLM calls;
  - multi-week runs;
  - review of the knowledge base by site engineers.
- **Dashboard** checks were screenshots, not automated UI tests.

---

## 8. Commands

```bash
pip install -r requirements.txt
cd frontend && npm install && npm run build && cd ..

python main.py serve      # open http://127.0.0.1:8000, press Start replay
python main.py test       # 56 automated tests
python main.py validate   # OPC UA pipeline validation report
python main.py evaluate   # reproduce the frozen evaluation
```
