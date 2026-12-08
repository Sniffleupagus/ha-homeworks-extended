# Lutron Homeworks Extended

Extended [Lutron Homeworks](https://www.home-assistant.io/integrations/homeworks/) integration for Home Assistant, adding support for device types beyond lights and keypads.

## Added device types

| Type | HA Platform | Protocol | Notes |
|------|------------|----------|-------|
| Sivoia shades | `cover` | SVS/SVSS/RSVS | Open, close, stop; position from scene presets |
| Ceiling fans | `fan` | FADEDIM/DL | 3-speed via dimmer module |
| CCO relays | `switch` | CCOCLOSE/CCOOPEN | Assumed state (no protocol feedback) |

## Requirements

- Lutron HomeWorks Interactive (Series 4/8) processor
- Network access to the processor via ser2net, NPort, or similar RS232-to-TCP bridge
- [HACS](https://hacs.xyz/) installed on your Home Assistant instance

## Installation

1. Add this repository as a custom repository in HACS (Integration type)
2. Install "Lutron Homeworks Extended"
3. Restart Home Assistant
4. The built-in `homeworks` integration will be overridden by this custom component

## Configuration

Add devices through **Settings → Devices & Services → Lutron Homeworks → Configure**. The options menu includes entries for covers, fans, and switches alongside the existing lights and keypads.

## Upstream

This is a testing fork. The goal is to contribute these additions upstream to:
- [dubnom/pyhomeworks](https://github.com/Sniffleupagus/pyhomeworks/tree/add-sivoia-cco-vacation) (library)
- [home-assistant/core](https://github.com/home-assistant/core) (integration)
