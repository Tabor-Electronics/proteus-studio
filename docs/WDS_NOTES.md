# Notes on Wave Design Studio compatibility

Proteus Studio aims to behave like Tabor's Wave Design Studio (WDS) so that
setups and scripts carry over. This page records what the Python code relies on
and what still has to be checked on real hardware.

## How the software talks to a Proteus

- **PXIe / driver path:** through `TEPAdmin.dll`, installed with the Proteus driver
  (`te_proteus_driver_*.exe`). Proteus Studio calls it unchanged, via pythonnet.
  Members used: `CProteusAdmin` (`Open`, `Close`, `GetSlotIds`, `GetSlotInfo`,
  `OpenInstrument`, `CloseInstrument`, `GetErrDescription`) and `IProteusInstrument`
  (`SendScpi`, `WriteBinaryData`, `ReadBinaryData`).
- **LAN:** a raw SCPI socket, default port **5025**, VISA resource
  `TCPIP0::<ip>::<port>::SOCKET`.

The GUI is a thin layer that turns user actions into SCPI. All instrument
intelligence lives in the firmware and the driver, so a Python GUI can fully
replace it.

## SCPI command map

`docs/scpi_map.csv` lists 989 symbolic command keys. For each key it gives the
SCPI string, its kind (query, set, or action) and the GUI area. The runtime copy
is `src/proteus_studio/commands/wds_commands.json`.

| GUI area | Keys |
|---|---|
| Digitizer | 166 |
| Quick Start / Modulation | 138 |
| Control / Trigger | 111 |
| Composer / Task table | 91 |
| Quick Start / Pulse | 56 |
| Markers | 49 |
| Channel / Output | 46 |
| Composer / Segments | 44 |
| System / Clocks, System / Info | 34 + 35 |
| Control: NCO-IQ, Run mode, Sync, Cross-instrument | 34 + 24 + 15 + 23 |
| Other | about 100 |

## Behaviour Proteus Studio reproduces

- **Standard waveforms** (`standard_waves.py`): sine, triangle, square, ramp, sinc,
  gaussian, exponential, DC, noise and PRBS, matching WDS output sample-for-sample
  (see `tests/test_standard_waves.py`).
- **Standard-waveform download:** the waveform for channel N goes into segment N:
  `:TRAC:DEF N,<length>`, `:TRAC:SEL N`, then the sample data. The sample count is
  bytes/2 for 16-bit DAC models and bytes for 8-bit models.
- **Large LAN uploads** are sent in 64 MiB blocks:
  `*OPC?;:TRAC:DATA<offset>#<n><len>` followed by the raw bytes.
- **Task tables** are written as binary rows with `:TASK:DATA`, after
  `:FUNC:MODE USER`. Porting this is the next step.

## Items to verify on hardware

1. **Channel select command:** the table uses `:INST:SEL`; the Proteus manual documents
   `:INST:CHAN`. Check which one current firmware accepts.
2. **Shared command table:** some keys (`:FUNC:SHAP`, `:MOD:TYPE`, etc.) belong to older
   Tabor series and are not Proteus commands. Mark them as panels get built.
3. **DAC sample size is model-dependent.** The AFG decides by model (`*IDN?`): P908x take
   8-bit samples, all other Proteus models 16-bit at every rate. `:SYST:INF:DAC?` is only asked
   for a model it doesn't recognise, because on a P9484M its answer changed with the
   instrument's state (see below). For the 8-bit models (P908x, e.g. P9082), check in the
   manual or on a unit:
   - what `:SYST:INF:DAC?` means and returns;
   - the 8-bit data format (assumed one unsigned byte per sample, 0-255, mid-scale 128);
   - the segment length step in 8-bit mode (the AFG uses multiples of 64 samples);
   - whether the DUC (IQ mode) exists and what sample size its interleaved IQ takes:
     the VSG always sends 16-bit interleaved I,Q today.
4. **System info queries:** confirm each `SYSTEM_*` / `*_REV` key returns the field its
   name says.
5. **PXIe download path:** confirm sample data reaches the instrument when downloading
   through the driver rather than LAN.

6. **Digitizer command spellings:** the RX capture uses the sequence proven on a
   P9484M (`:DIG:CHAN:SEL 1`, `:DIG:ACQuire:FRAM:DEF n,len`, `:DIG:ACQuire:FRAM:CAPT`),
   which differs from the command table (`:DIG:CHAN CH1`, `:DIG:ACQ:DEF`). Check whether
   the table entries also work, then make them consistent.
7. **Hardware RX trigger:** the scope triggers in software on a free-running capture.
   Hardware trigger sources (`:DIG:TRIG:SOUR CH1/EXT/TASK1`) need the capture-complete
   handshake confirmed before they can be used.

8. **DUC IQ rate:** the VSG takes IQ rate = `:FREQ:RAST` / interpolation, as in the proven
   DUC script (1.125 GS/s IQ at 9 GS/s, X8). Confirm the generated symbol rate with the VSA.
9. **DDC data format:** the RX decodes interleaved I,Q words, offset-binary with mid-scale
   16384, as in the proven script. Words are auto-detected as 32-bit (upper half unused)
   or 16-bit. Confirm on hardware and simplify `rf.decode_ddc` once known.
10. **DDC decimation:** read from `:DIG:DDC:DEC?`. If that query isn't supported, 16 is
    assumed: check the VSA's IQ sample rate against a known tone.
11. **RX channel 2 DDC:** uses `:DIG:DDC:CFR2` / `:DIG:DDC:PHAS2`; the proven script only
    used channel 1.

## Confirmed on hardware

- **P9484M, firmware 1.240.36, LAN:** direct-mode (AFG) playback at 9 GS/s plays 16-bit
  samples cleanly (1 GHz sine, 1,152 samples). 8-bit data at 9 GS/s is refused (error 205,
  or "unfinished operation") or comes out garbled.
- **P9484M:** `:SYST:INF:DAC?` answered `M0` once (with the channel still at X8 interpolation)
  and `M1` later (after direct-mode playback at 9 GS/s). What M0/M1 mean needs checking in
  the manual; it is not used to pick the AFG sample size for known models.
- **P9484M:** `:SOUR:MODE DIR` does not reset interpolation. After DUC use, `:SOUR:INT?` still
  reads `X8` and a direct-mode waveform plays at 1/8 of `:FREQ:RAST`. The AFG sends
  `:SOUR:INT NONE` before setting the rate.

Record anything confirmed on hardware here.
