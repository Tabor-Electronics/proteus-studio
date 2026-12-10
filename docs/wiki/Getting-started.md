# Getting started

## Install (Anaconda)

Proteus Studio runs on the **proteus-driver** package, so both repositories sit side by side
in `PycharmProjects`. In **Anaconda Prompt**:

```
cd %USERPROFILE%\PycharmProjects
git clone https://github.com/Tabor-Electronics/proteus-driver.git
conda create -n proteus-studio python=3.12 -y
conda activate proteus-studio
cd proteus-studio
pip install -e "..\proteus-driver[dll,lan,dev]"
pip install -e ".[dll,lan,gui,dev]"
```

Add `ai` to the list (`".[dll,lan,gui,dev,ai]"`) to use the AI assistant. The
[README](../../README.md) has the alternatives.

## Run

```
conda activate proteus-studio
cd %USERPROFILE%\PycharmProjects\proteus-studio
proteus-studio
```

`proteus-studio --only scope vsa` opens just those panels (by file name).

## Connect

Pick a **Transport** in the header, then **Connect**:

| Transport | Address box | When |
|---|---|---|
| **Simulation** | leave empty | No instrument. TX channel N is looped back to RX channel N, so everything can be tried. |
| **DLL** | PXI slot number | A Proteus in a PXIe chassis, through Tabor's DLL |
| **LAN** | IP address | A desktop or benchtop Proteus on the network |

**Find on LAN…** scans for instruments: the PC's ARP table, VISA's list and every address on
the local subnet (all of 169.254.x.x when the PC is cabled straight to the instrument). Each
address is asked `*IDN?` on port 5025; Proteus units are listed as they answer. Double-click one
to connect. The transport switches to LAN on its own.

The status bar at the bottom shows the connected instrument's identity, for example
`Tabor Electronics,P9484M,000002220992,1.240.36`.

## A first signal in two minutes

1. Connect (Simulation is fine).
2. In **Direct · AFG + Scope**, set **Frequency** to 100 MHz and press **Download & play**.
3. Open the **RX · Scope** side, press **Copy settings from TX**, then **Run**.

Or type into the **Ask AI** bar: *"play a 100 MHz sine on channel 1"*. The AFG tab fills in,
the scope copies the settings and starts.
