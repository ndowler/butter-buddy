# USB-Ethernet tether (Jetson ↔ PC)

The body and brain talk over a USB CDC-NCM gadget link on an isolated subnet.
Target RTT is <2 ms.

| Host | IP |
|---|---|
| PC (brain) | `192.168.55.1` |
| Jetson (body) | `192.168.55.2` |

## Jetson side: bring up the USB device-mode gadget

JetPack ships with a USB device-mode framework. The Developer Kit's USB-C port
can act as a CDC-NCM/ECM gadget so the PC sees the Jetson as a wired NIC.

1. Confirm the gadget interface exists (often `l4tbr0` / `usb0` from the stock
   `nv-l4t-usb-device-mode` service):

   ```bash
   ip link show
   ```

2. Give it the static address on the isolated subnet. Create
   `/etc/systemd/network/10-buddy-usb.network`:

   ```ini
   [Match]
   Name=usb0 l4tbr0

   [Network]
   Address=192.168.55.2/24
   ```

   Then `sudo systemctl enable --now systemd-networkd`.

   If you are not using the stock gadget, configure one with `libcomposite`
   (CDC-NCM is lower-overhead than ECM and preferred):

   ```bash
   sudo modprobe libcomposite
   # ... configfs gadget setup creating a ncm function ...
   ```

   A ready-made script lives in many Jetson community repos; CDC-NCM is the
   function to select.

## PC side: claim the new interface

When you plug in the USB-C cable, a new interface appears (e.g. `enxAABBCC...`
or `usb0`). Assign the `.1` address:

```bash
# replace enpUSB0 with the actual name from `ip link`
sudo ip addr add 192.168.55.1/24 dev enpUSB0
sudo ip link set enpUSB0 up
```

To make it permanent with NetworkManager:

```bash
nmcli con add type ethernet ifname enpUSB0 con-name buddy-usb \
  ipv4.method manual ipv4.addresses 192.168.55.1/24
```

## Verify (Phase 2 acceptance)

```bash
# from the PC
ping -c 60 192.168.55.2     # expect <2 ms, 0% loss for 60s
# from the Jetson
ping -c 60 192.168.55.1
```

Once ping is stable, the brain binds `0.0.0.0:8000` and the body connects to
`ws://192.168.55.1:8000/ws` (set in `body/config.yaml`).

## Bluetooth (deferred to v2)

A2DP audio adds 150–250 ms — more than the entire latency budget — so v1 is
USB-only. A BLE-control + local-buffering untethered mode is sketched as a
future feature flag but is intentionally not built in v1 (PRD §12).
