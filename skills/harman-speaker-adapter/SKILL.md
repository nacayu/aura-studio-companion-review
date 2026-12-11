---
name: harman-speaker-adapter
description: Adapt the Aura Studio Windows companion to another user-owned Harman Kardon or JBL speaker, including device discovery, protocol investigation, initialization, capability verification, and model-specific profiles. Use when extending this companion to a different speaker model; do not assume another model shares Aura Studio 5 commands.
---

# Harman speaker adapter

Extend the Windows companion using the actual target device and its current official app behavior. Start by reading the repository's `README.md`, `profiles.py`, `transport.py`, and the existing capability evidence. The repository path is the project containing this skill; if the skill was installed independently, ask for the project path only if it cannot be found.

1. Identify the exact model, variant, firmware, Windows version, paired device, and official app capabilities. Make a feature matrix with statuses: verified on the exact device, read-only, researched, unsupported, and unknown. A related model or a successful Bluetooth write is not proof of feature support.
2. Initialize using normal Windows Bluetooth pairing and the existing GUI's connect flow. Use read-only PnP checks and bounded BLE discovery first. If direct scanning fails, explain any temporary interruption before asking the user to release the phone's controller or briefly enter pairing. Do not erase pairings or alter drivers.
3. Implement a separate model profile for identity and transport. Match a live advertisement against the appropriate model and stable paired-device identity before opening GATT; random LE addresses can rotate. If identity mapping is not proven, stop before writes. Discover services by UUID, not fixed handles. Adapt `paired_classic_address` or present device selection where Windows names differ; do not persist someone else's device address.
4. Research the exact command and response before implementation. Trace initialization, capability discovery, request serialization, service/characteristic, acknowledgement, notification, timeout, and device readback. The AA envelope and Aura Studio 5 token map are model-specific observations, not a universal Harman API. Do not bundle the official app, firmware, credentials, or personal captures into a public package.
5. Add each capability independently. Validate read operations first. For reversible write tests, save the original state, make a small bounded change, require device response and readback, then restore and verify the original state in `finally`. Treat response timeouts, mismatches, and disconnected sessions as unknown, not success. Avoid firmware updates, factory resets, and arbitrary raw-write interfaces unless the user explicitly requests them and the exact procedure is understood.
6. Expose only capabilities supported by the detected device. Keep UI state synchronized with device responses, not optimistic clicks. Update the feature matrix and model-specific initialization notes. Run parser checks and real Windows/device tests; report hardware and firmware coverage and any gaps clearly.

Use the existing `probe.py` for the Aura Studio 5 as an example of a bounded diagnostic. Its PID, address offsets, GATT UUIDs, protocol fields, and commands must not be reused for another model without independent evidence. The `research` directory may contain local proprietary binaries or disassembly; do not distribute it.

For macOS work, read `docs/MACOS.md` before changing discovery: CoreBluetooth uses a platform-specific identifier, and the Windows PnP lookup must be replaced. For AI integration, read `docs/MCP.md`; ensure the desktop UI and MCP do not accidentally compete for the same device session. Neither document implies that macOS or other speaker models have already been validated.
