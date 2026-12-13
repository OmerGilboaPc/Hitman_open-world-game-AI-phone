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
Milestone 1 built the **Grand Lobby**; Milestone 2 opened it up into a connected hotel:

| Area | What is there | How you get there |
|---|---|---|
| **Grand Lobby** | reception, two lounges, grand stair, mezzanine, elevator bank, main entrance | start |
| **The Orangery** (restaurant) | glazed foyer, double-height dining room under a lantern skylight, black-and-white checker marble, 11 laid tables, wine wall, waiter station, maître d' stand, two chandeliers | glass double doors, lobby east wall |
| **Bar 31** | walnut and onyx counter with stools, lit back bar, fireplace lounge, sofas and club chairs | double doors, lobby west wall |
| **Kitchen** | range line under a hood, heated pass, prep and sink counters, dish station, shelving, locked cold room | swing door from the restaurant; staff door from the service corridor |
| **Staff corridor** | back office, security room (live CCTV monitors), locked store, service stair | *Staff only* door and concealed door behind reception |
| **First floor** | carpeted guest corridor, elevator hall, rooms 101 (king), 102 (twin), Suite 103 (living room + bedroom), housekeeping, locked rooms 104/105 | grand stair → mezzanine door, service stair, or the three elevators |

The service stair and the elevators link the two floors. Staff-only areas are reachable but are
not yet guarded by any rules (disguises and permissions arrive with Milestone 4).

## Player

The Contractor — an anonymous professional in a dark suit. Third-person over-the-shoulder view.

| Verb | Milestone 1 status |
|---|---|
| Walk / run (analogue speed) | Implemented |
| Crouch, crouch-walk | Implemented |
| Camera orbit with collision | Implemented |
| Doors | Automatic: swing open away from you as you approach (Milestone 2); some are locked |
| Elevators | Interact to call a car and to ride between the lobby and the first floor (Milestone 2) |
| Interact (items, NPCs) | Contextual button/key now drives elevators and locked-door feedback; items in Milestone 5 |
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

In Milestones 1–2, NPCs are **static ambient performers** — they have no AI, perception or
navigation yet. Milestone 2 cast (26 in total): receptionist, guests, guards and a security
officer at the CCTV desk, maître d', waiters, seated diners, bartender and bar guests, two chefs,
housekeepers and an office clerk, using idle, look-around, talk, phone, documents, drink, wait,
sit and sit-at-table clips. Characters in rooms you cannot see are neither drawn nor animated.

## Controls

**Touch (landscape):** left-thumb dynamic joystick (double-tap to lock run), right-thumb drag to
look, buttons for Run, Crouch, Interact (contextual), Action, Items, Pause.
**Desktop:** WASD/arrows, mouse look (pointer lock), Shift run (Caps Lock toggles), C crouch,
E interact, Esc pause.

## Tone & audio direction (planned)

Restrained, cinematic, adult. Ambient lobby soundscape (murmur, footsteps on marble, distant
piano), original music only. No gore focus.
