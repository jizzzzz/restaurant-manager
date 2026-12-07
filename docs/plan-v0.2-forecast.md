# v0.2.0 plan: forecasts and AI insights

Status: planned, not started. Work happens on the `v0.2-forecast` branch.
Tracking issue: see the **v0.2.0** milestone.

## Goal

Restaurant Manager predicts tomorrow and the coming week, and tells the owner what to do about it,
while staying **offline-first** and running on a low-end PC or a Raspberry Pi.

## Ground rules

1. **The app does all the maths.** Every forecast, trend and effect is calculated by the app's own
   engine from the local database.
2. **The AI model never sees raw data.** No bills, customer names, phone numbers, GSTINs or sales
   rows. It only receives the metrics the engine has already calculated.
3. **The AI never writes numbers.** It writes placeholders such as `{prep.biryani}` and the app fills
   them in. A line with an unknown placeholder is dropped.
4. **Everything works without the AI.** Rule-written insights are always shown; the AI summary is an
   optional extra.
5. **Never slow down service.** The AI runs only after day closing, as a separate low-priority
   process, and only if enough memory is free.

## Features

| Feature | Owner sees |
| --- | --- |
| Sales forecast | Tomorrow and next 7 days: expected sales (Rs) and bills, with a low-high range |
| Item prep list | Expected quantity per dish tomorrow, with a range |
| Busy hours | Expected bills per hour tomorrow |
| Month-end projection | Projected sales, expenses and profit for the month |
| Fast and slow movers | Dishes whose demand jumped or dropped against their usual level |
| Forecast accuracy | How close last week's forecasts were |
| Insights | 5-8 short, practical lines (rule-written, optionally AI-written) |

## Factors

| Factor | Source | Internet |
| --- | --- | --- |
| History | Weekday, hour, trend, salary-week effect from the database | No |
| Festivals and holidays | Built-in Indian calendar by state; owner adds local ones | No |
| Local events and busy routes | Owner marks days (match, market day, road closure, wedding season); the app learns each kind's effect | No |
| Weather | Open-Meteo forecast (free, no account); only the town's location is sent | Optional |
| Learned effects | After each festival, event or rainy day, the real effect is measured and reused | No |

Live traffic data needs paid map APIs, so it is out of scope for v0.2.0.

## AI model

Benchmark on the development PC (AMD A6-9220e, 2 cores at 1.6 GHz, 3.7 GB RAM, under load from a
browser), llama.cpp b13047, Q4_K_M, 345-token metrics prompt, 2 threads:

| Model | Total time | Peak RAM | Quality |
| --- | --- | --- | --- |
| Qwen2.5-0.5B-Instruct | 5.4 min | 0.6 GB | Unusable: echoed metrics and reversed the rain effect |
| Qwen2.5-1.5B-Instruct | 6.2 min | 1.7 GB | Correct but generic, no figures |

Prompt reading was more than a third of the time, so a fine-tuned model with no long instructions
should be much faster.

Decision: fine-tune **Qwen2.5-0.5B (Apache 2.0)** with LoRA for this single task:

- **Input:** compact metrics in a fixed code format.
- **Output:** 5 insight lines using placeholders.
- **Training data:** 3,000-5,000 metric sets from the engine running on simulated restaurants
  (no real data), with answers from a larger teacher model, filtered automatically.
- **Training:** a notebook on a free Colab or Kaggle GPU (about 30-60 min), exported to GGUF Q4.
- **Targets on the dev PC:** about 0.5 GB RAM and 1-2 min, with no wrong facts. Measure against the
  table above.
- **Shipping:** an optional download from Settings, hosted as a GitHub release asset.

## Steps

- [ ] 1. Forecast engine (`restomgr/forecast/`): daily sales, items, hours, month-end, accuracy
- [ ] 2. Festivals and holidays calendar, plus owner-marked local events
- [ ] 3. Weather forecast (optional, cached, works offline from the last fetch)
- [ ] 4. Fast and slow movers, and rule-written insights
- [ ] 5. Screens: forecast card on home, prep list, busy hours, insights page; demo-mode history
- [ ] 6. Tests for every calculation
- [ ] 7. Training-data generator (simulated restaurants to metrics to placeholder answers)
- [ ] 8. Colab/Kaggle fine-tuning notebook and GGUF export
- [ ] 9. Benchmark the fine-tuned model on the dev PC against the table above
- [ ] 10. AI runner: after day closing, low priority, memory check, placeholder validation, fallback
- [ ] 11. README, screenshots and demo GIF; release v0.2.0
- [ ] 12. Launch posts (held until this release)
