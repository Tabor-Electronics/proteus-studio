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
3. **8-bit models (P908x)** need uint8 sample data.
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

Record anything confirmed on hardware here.
