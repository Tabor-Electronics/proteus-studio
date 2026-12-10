# AI assistant

Describe what you want in plain English. The AI drives the instrument through the same code
as the tabs. The tabs then show what it set up, and the RX side measures it.

## Setting up

Install the `ai` extra, set **one** API key, then restart Anaconda Prompt:

```
pip install -e ".[ai]"
setx ANTHROPIC_API_KEY "your-key"        (Claude)
setx GEMINI_API_KEY "your-key"           (Gemini)
```

Keep keys in the environment, never in project files: the repository is public. The
**AI assistant** tab (under Tools) picks the provider (**Auto**, **Claude**, **Gemini**).
`PROTEUS_AI_MODEL` and `PROTEUS_GEMINI_MODEL` override the model.

## Where to ask

- **The Ask AI bar** at the bottom of every view. Your question goes with that view's settings
  for both panels, and the short answer appears under the bar.
- **The AI assistant tab** (Tools), which keeps the whole conversation, including questions asked
  from the bar.

In the tab, **Show SCPI** lists every command the AI sent (off by default on hardware) and
**Dry run** runs against the simulator. A timing line under each answer splits the time
between the AI and the instrument.

## What it does

| You say | It uses | Then |
|---|---|---|
| "a 100 MHz sine", "a 30 % square at 1.7 GHz" | the **AFG** (direct mode) | TX: AFG shows it; RX: Scope copies it and runs |
| "16QAM at 1.2 GHz, 10 MS/s", "AM at 900 MHz", "a Gaussian pulse" | the **VSG** (DUC) | TX: VSG shows it; RX: VSA copies it and runs |
| "move it to 1.5 GHz", "make it a square" | rebuilds the AFG waveform, keeping frequency, rate and settings | never touches the NCO on a direct channel |
| "max sample rate" | rebuilds at the new rate so the frequency stays put | |
| "add 25 dB SNR noise", "remove the impairments" | replays with impairments changed | see [Impairments](Impairments.md) |
| "measure it", "what's the EVM?" | captures through the DDC and measures | reports numbers only from a measurement |

### Rules it follows

- **Two paths.** Plain waveforms go to the AFG. Modulated signals go to the VSG, and so does
  a CW tone when you ask for the NCO, IQ or an RF carrier. The rate rules of
  [the instrument](The-Proteus-instrument.md) are enforced, and an IQ rate above 2.5 GS/s is
  refused.
- **Honest results.** A waveform's frequency and error describe what was **built**. The AI only
  calls an output clean after measuring it.
- **No substitutions.** If it can't make what you asked for, it says so rather than playing
  something close.
- **Switching views.** After it plays something from the other pair, the window switches to
  that view and says which channel changed mode, for example
  "CH1 switched Direct → IQ".

## Tools it has

`play_standard` (AFG), `play_rf_signal` (VSG/DUC), `measure_rx` (DDC capture and analysis),
`set_channel`, `run_command` and `query` (any WDS command key or SCPI), `search_commands`,
and `check_errors`.
