# Game Design — *Aurelian: A Contract in the Grand Hotel*

An original third-person stealth / social-infiltration game set in a single, dense luxury hotel.
Inspired by the *genre* of sandbox assassination games; it uses no characters, maps, logos, music
or other material from any existing franchise.

## Pillars

1. **One place, known deeply.** A single grand hotel (lobby, restaurant, bar, kitchens, staff
   corridors, guest floors, rooftop) that rewards observation and replay, rather than a large but
   shallow open world. "Open world" here means *open-ended*: any route, any order.
2. **Social stealth.** Blending in matters more than hiding in shadows. Guests, staff and security
   each have places they belong; disguises change where you may go and who will notice you.
3. **Readable, systemic AI.** NPCs follow schedules and react to what they perceive. Every
   reaction is telegraphed (posture, look-at, voice line, icon) so the player can learn the rules.
4. **Believable, premium presentation.** Real-world proportions, physically based materials and
   baked global illumination. No cartoon or low-poly look.
5. **Phone first.** Sessions of 5–20 minutes, landscape touch controls designed for two thumbs,
   no precision aiming required, generous auto-save.

## Setting

**Hotel Aurelian**, est. 1931 — a restored art-deco grand hotel in a modern European city.
Marble, walnut, brass and backlit onyx in the public areas; utilitarian staff zones behind them.
The vertical slice is the **Grand Lobby**: reception, two lounges, a mezzanine reached by a
grand stair, elevator bank, doors to *The Orangery* restaurant and *Bar 31*, and staff doors.

## Player

The Contractor — an anonymous professional in a dark suit. Third-person over-the-shoulder view.

| Verb | Milestone 1 status |
|---|---|
| Walk / run (analogue speed) | Implemented |
| Crouch, crouch-walk | Implemented |
| Camera orbit with collision | Implemented |
| Interact (doors, items, NPCs) | Button exists; no interactables yet (Milestone 5) |
| Inventory | Panel exists; empty (Milestone 5) |
| Disguises, blending | Planned (Milestone 4/5) |
| Takedowns, distractions | Planned (Milestone 5) |

## Core loop (target)

1. **Arrive** in the lobby as a guest with a contract briefing.
2. **Explore and observe** — learn NPC routines, find opportunities (overheard conversations,
   staff schedules, access keys).
3. **Infiltrate** — acquire disguises, open new areas, create distractions.
4. **Execute** the contract via one of several authored opportunities or improvisation.
5. **Exit** by one of several routes; rated on stealth, collateral, and time.

## NPCs (target behaviour)

- **Guests**: schedule-driven ambient life (check-in, lounge, phone calls, dining).
- **Staff**: receptionists, porters, waiters, cleaners — job loops; notice trespassers in staff areas.
- **Security**: patrols, posts, investigate noise and suspicious behaviour, escalate.
- **Targets**: authored schedules with opportunity hooks.

Awareness model (planned): vision cone + distance + light level + stance + disguise
compatibility, accumulating suspicion with clear UI feedback.

In Milestone 1, NPCs are **static ambient performers** (idle, phone call, talking) — they have no
AI, perception, or navigation yet.

## Controls

**Touch (landscape):** left-thumb dynamic joystick (double-tap to lock run), right-thumb drag to
look, buttons for Run, Crouch, Interact (contextual), Action, Items, Pause.
**Desktop:** WASD/arrows, mouse look (pointer lock), Shift run (Caps Lock toggles), C crouch,
E interact, Esc pause.

## Tone & audio direction (planned)

Restrained, cinematic, adult. Ambient lobby soundscape (murmur, footsteps on marble, distant
piano), original music only. No gore focus.
