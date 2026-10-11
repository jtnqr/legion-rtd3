# Troubleshooting and field notes

These notes separate deployed observations from hypotheses and optional workarounds.
Reference machine: Lenovo Legion 5 15ACH6H, Ryzen 7 5800H, RTX 3060 Laptop GPU,
Fedora 44. Findings were collected during September–October 2026 sessions and
compared with deployed files on October 11. They are not guarantees for other
firmware, panels, kernels, compositors, or NVIDIA releases.

## Start without waking the GPU

Discover the NVIDIA display controller; do not assume renderD129 or a fixed PCI address:

```bash
for dev in /sys/bus/pci/devices/*; do
    [ "$(cat "$dev/vendor" 2>/dev/null)" = 0x10de ] || continue
    case "$(cat "$dev/class" 2>/dev/null)" in
        0x0300*|0x0302*)
            printf '%s\n' "$dev"
            cat "$dev/power/runtime_status" "$dev/power_state" "$dev/power/control"
            ;;
    esac
done
```

`suspended` plus `D3cold` is evidence of runtime sleep at that instant.
`auto` permits sleep; it does not prove sleep. An external display driven by NVIDIA
is a legitimate active workload. `nvidia-smi`, NVML queries, and offloaded test
programs intentionally wake the GPU; do not use them as passive sleep checks.
Mutter can retain idle NVIDIA handles while runtime status is suspended.
An open handle alone does not identify a wake-lock culprit.

Check power source, active applications, and all NVIDIA PCI functions before
blaming the compositor. TLP may write `power/control=on` on AC, including on the
companion audio function or upstream bridge. A root port, HDMI audio stream,
monitor, or poller may explain an active GPU. Do not indiscriminately remove PCI
functions or disable audio to force a desired diagnostic result.

## Vulkan offload does not follow OpenGL automatically

The hybrid session generator selects the iGPU Vulkan ICD. The original `prime-run`
set OpenGL/PRIME variables but inherited that Vulkan restriction. The corrected
wrapper overrides both `VK_DRIVER_FILES` and `VK_LOADER_DRIVERS_SELECT` for its
child process, selecting the Fedora NVIDIA ICD.

Verify the installed ICD exists and the effective wrapper is the intended copy:

```bash
command -v prime-run
ls /usr/share/vulkan/icd.d/*nvidia*.json
VK_DRIVER_FILES=/usr/share/vulkan/icd.d/radeon_icd.x86_64.json \
VK_LOADER_DRIVERS_SELECT='*radeon*' prime-run vulkaninfo --summary
```

The October 3 test returned exit code 0 and
`deviceName = NVIDIA GeForce RTX 3060 Laptop GPU` (spacing omitted here).
This is a historical offload test, not a claim that every later driver was tested.
The wrapper currently assumes Fedora's `nvidia_icd.x86_64.json` path. Other
packaging layouts require adapting it; 32-bit applications require separate
validation. Do not install a static Radeon-only global override: it can break
Dedicated/MUX mode.

### Brave and Electron

In isolated tests, native Wayland Brave used the compositor-selected AMD render
node despite PRIME variables. Xwayland Brave reported NVIDIA with no GPU-process
crash in the test. This is a tested configuration limitation, not a universal
Chromium promise. Keep ordinary browsing on native Wayland unless offload is
needed. For an explicit isolated test, use a temporary profile and
`prime-run brave-browser --ozone-platform=x11 --user-data-dir=<test-directory>`.
Do not overwrite normal launchers or force a render node to change this globally.
A running browser's single-instance IPC can silently reuse its original GPU and
ignore the new launch environment. Quit normally or isolate the test profile.
OpenGL success is not evidence of correct Vulkan/WebGPU selection.

## Mutter primary GPU and EGL

Mutter's preference is a udev TAG on the DRM card, not an ENV property on PCI.
The previous ENV rule was rejected and failed to express the preference. The
corrected AMD/Intel rules retain normal GLVND vendor configuration.

Do not add `/etc/glvnd/egl_vendor.d/00_mesa.json` or reorder NVIDIA's vendor file
to force Mesa onto a secondary NVIDIA display device. On this machine the
workaround broke accelerated cross-GPU display sharing and caused shell failures.
Brief EGL probing does not prove a persistent wake lock.

```bash
udevadm info --query=property --name=/dev/dri/card0
command -v legion-rtd3
legion-rtd3 doctor
```

Discover the AMD card rather than assuming card0; inspect its `TAGS` property.
Mutter chooses its primary GPU at session startup. Reloading udev rules alone
cannot migrate the running Wayland compositor. Schedule a normal logout after
saving work; rebuilding an initramfs is needed only if it contains stale rules.
The deployed `/usr/local/bin/legion-rtd3` was found stale on October 11, still
recommending the removed EGL override; the user-local copy matched the repository.
Check both copies before trusting contradictory diagnostic messages.

## USB-C dock and external monitors

On the reference laptop external display outputs require NVIDIA. A dock attached
while it is in D3cold was observed enumerating USB but failing DP link training;
the MST hub appeared as `VMM5300 ROM` with no modes. A later GPU wake did not
recover that latched connection. Wake the correct GPU, then physically reconnect
the dock if this symptom occurs; do not reboot or kill the desktop first.

`82-dock-dgpu-wake.rules` matches USB `2109:8886` and PCI `0000:01:00.0`.
Those values are machine/dock-specific, not universal. Verify with `lsusb` and
PCI sysfs before installation. Remove events use `ENV{PRODUCT}` because USB
sysfs attributes may already be gone. The rule permits runtime sleep on detach;
it cannot guarantee the display driver releases every active reference.

The hotplug re-arm rule and dock wake rule are distinct mechanisms. Test both
attach and detach with sysfs status. HDMI-only attachment has no matching USB
trigger; do not claim this dock rule solves all sleeping-HDMI detection.

## Washed-out colors: distinguish ABM from mode timing

TLP's power-saver/SAV ABM default re-enabled adaptive contrast even when AC and
BAT were set to zero. Include all three in the ABM drop-in:

```ini
AMDGPU_ABM_LEVEL_ON_AC=0
AMDGPU_ABM_LEVEL_ON_BAT=0
AMDGPU_ABM_LEVEL_ON_SAV=0
```

Inspect `/sys/class/drm/card*-eDP-*/amdgpu/panel_power_savings` on each relevant
power profile. `amdgpu.abmlevel=0` is also deployed on the reference laptop; the
Makefile does not edit kernel arguments. Revert by restoring the backed-up TLP
configuration and removing only the added argument from the appropriate boot
entries. TLP may overwrite a one-time sysfs write during the next profile change.

### BOE NV156FHM-NY8 panel case

A generic CVT 60.015 Hz mode showed a warm cast/contrast change. A custom EDID
with a 59.997 Hz Extended VBLANK mode preserving native line/pixel timing was
used as a workaround. The electrical/T-CON explanation is a hypothesis; visual
improvement is not a panel measurement or proof of a hardware defect.
Do not distribute this EDID as a generic fix for other panels.

The live GNOME governor selects the closest rate, checks color/RGB state before
skipping an update, and applies `sdr-native` plus full RGB. Its enum values on the
observed Mutter version are color mode 2 and RGB range 2 (1 is auto).
The optional repository patch is only a partial change, not a complete copy of
all live governor modifications. Validate it against the exact extension version
before use. Custom EDID and kernel parameters are not installed by this project.
Back up original EDID/boot configuration and keep a recovery boot entry.
GNOME Display Settings can rewrite `monitors.xml`; verify after GUI changes.

## Fn+Q and TLP profile synchronization (optional, not installed)

The deployed `legion-power-sync` user daemon polls `platform_profile` notifications,
waits 200 ms for EC settling, and sets the UPower PowerProfiles D-Bus profile.
It maps low-power to power-saver, balanced to balanced, and performance to
performance; on battery its target performance profile is clamped to balanced.
A companion TLP drop-in sets `PLATFORM_PROFILE_ON_AC`, `..._ON_BAT`, and
`..._ON_SAV` to empty strings to prevent TLP from overriding hardware selection.
The service was active during the October 11 inspection.

This is a separate hardware integration, not required for RTD3. Do not install
it universally: model-specific EC mappings, AC paths, authorization and profile
backends differ. The current daemon listens for hardware-profile changes, not
all AC changes, so its battery clamp must not be described as a complete
power-transition safety mechanism. Keep it documented rather than silently
adding it to `make install`. Rollback restores the prior profile backend/config
and disables only the optional user service after choosing a normal OS profile.

## Mouse lag, clocksource, and cross-core time (machine-specific)

The initial Reverse PRIME diagnosis did not explain the reported lag in Dedicated
mode. Record that negative result rather than treating hybrid copy overhead as
the proven cause. Inspect clocksource, CPU governor/EPP, monitor timing and logs
before attributing high-polling-rate lag to NVIDIA.

September sessions reported a CPU0 TSC offset, clocksource fallback, and backwards
time assertions in Chromium/Electron. The deployed workaround is `tsc=reliable`
with system AND user systemd manager `CPUAffinity=1-15`. October 11 inspection
confirmed the configuration and active `tsc`; it did not rerun the historical
cross-core monotonicity experiment. Firmware/AGESA causation and any fTPM link
remain hypotheses. A cold-boot/resume matrix was not established.

Never copy CPU ranges to a different machine, recommend `tsc=reliable` alone,
or disable/clear TPM as routine troubleshooting. Bypassing clock checks can
expose inconsistent counters. This workaround belongs outside the installer.
Rollback must be coordinated: restore the normal clocksource policy and original
systemd affinities together, then verify after a planned reboot. No reboot is
required merely to read the configuration.

## GNOME extension transition failures

Historical fixes addressed parallel profile-driven extension toggles colliding
with display modesets: 350 ms debounce, sequential D-Bus operations, state checks,
and idempotent prototype restoration. Desktop Cube captured its own monkey-patch
wrappers and recursed; a later Burn My Windows/Quake global animation-hook conflict
was treated separately. Preserve these distinctions rather than one generic
'GNOME/NVIDIA crash' diagnosis. Extension-local patches are not installed here.

Check extension versions/state and shell logs, then reproduce with controlled
individual toggles. Save work before any session restart. Restore backed-up
extension files for rollback. Do not disable every extension or erase settings
as the first step. Idle extension power savings were not quantified; no universal
zero-watt claim is supported by these notes.

## Flatpak video and compositor migration

Flatpak ICD paths and runtime extensions differ from host paths. Do not assume
the host environment generator controls every sandbox. mpv decoder selection
(NVDEC versus VA-API) is separate from renderer selection (Vulkan versus OpenGL).
Historical Jellyfin MPV Shim integration used a per-app Python startup hook for
power-aware renderer filtering and playback logic for decoder selection. This
is app/runtime-version-specific and not part of the project installer.
TLP's low Radeon DPM profile was reported limiting the APU to 200 MHz with output
frame drops on 4K playback. Check actual clocks and decoder/output frame counters;
a hardware-acceleration feature flag alone does not prove successful decoding.

Niri/DMS integration is separate from Mutter rules and GNOME extensions. DMS's
nearest-60 Hz selection and AC restoration state must be checked in its running
DisplayService implementation. Missing saved restoration state is not proof of
why a previous switch failed. Do not change GPU policy to fix desktop-shell
configuration. Keep GNOME fallback, dock scaling and user shortcuts intact.

## Historical changes and evidence boundaries

- September 23–24: initial core, Intel selection logic, hotplug/diagnostic additions,
  then EGL override removal and dock wake rule (`8cfe4a3`).
- September follow-up sessions: ABM SAV fix, panel/governor refinements, Fn+Q sync,
  extension conflicts, clocksource workaround, and Flatpak playback investigation.
- October 3: explicit NVIDIA Vulkan wrapper verified despite inherited AMD filters.
- October 11: repository/deployment comparison found missing wrapper, ABM and
  Mutter-tag changes, a partial governor patch, and stale system-wide diagnostics.

Archived fix scripts are historical deployment aids, not authoritative installers.
Read them for provenance; never execute the archive to 'catch up' a current system.
For every new report record hardware, firmware, kernel/driver/compositor versions,
power source, active monitors, command output, exact changed files and rollback.
No session claims in this document replace a fresh functional test.
