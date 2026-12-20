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
| Crouch, crouch-walk | Implemented (Phase 3: grounded poses, enter/exit transitions, no standing up under low ceilings) |
| Jump | Phase 3: a short, grounded hop (~0.45 m) over low obstacles and onto low furniture; no double jump; from a crouch the first press stands you up |
| Camera orbit with collision | Implemented |
| Doors | Automatic. Phase 3: hinged doors open one way, the way a real door would (guest rooms into the room, the bar's doors into the bar...), kitchen doors swing both ways. A door opens toward you only when you head into it or face it (it does not swing into someone walking past or waiting beside it); a moving leaf pushes a person aside or stops, and never closes on someone in the doorway; some are locked |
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

Since **Milestone 3** NPCs navigate the whole hotel (both staircases, every unlocked door, never
locked rooms or lifts), steer around each other and the player, and follow schedules. Staff walk
their rounds; nine guests drift between the lobby, *Bar 31* and *The Orangery* during the evening
(the clock starts at 19:30), taking free seats, standing at the bar or striking up a
conversation. Seats are never double-booked. Still **no perception or stealth reactions**
(Milestone 4). The authored Phase 3 behaviours below remain the source of each person's posts,
performances and rounds:

- *idle*: a set of performances for that person (a receptionist alternates between paperwork and
  looking up, a guard looks around, diners talk and look about), switched at varied intervals
  so neighbours never loop in sync;
- *route*: walk a loop of points with a pause, a facing and performances at each (the floor
  waiter goes to the kitchen pass through the kitchen door, then to the centre tables and the
  window tables; the porter goes between the luggage, the entrance and the lifts; a guard
  patrols the lobby and another the staff corridor; housekeeping knocks on guest-room doors; a
  guest walks from the lifts to Room 102 and back). Walkers open the doors on their way, wait
  for them, pause if the player is in their path, and are solid.

Phase 3 cast (48): reception desk (receptionist, duty manager, two guests at the counter),
lobby (porter, guard at the lifts, patrolling security officer, a conversation in the lounge,
a guest in an armchair, a guest on the phone by the window), *The Orangery* (maître d', a station
waiter, a floor waiter and a second waiter on rounds, ten seated diners), *Bar 31* (bartender
working the counter, a bar waiter, two guests at the counter, a conversation, a seated pair over
a game of chess), kitchen (three chefs at the line, prep and cold store, a waiter at the pass),
staff wing (corridor patrol, housekeeper, office clerk, a security officer at the monitors and
another on duty in the security room), first floor (housekeeping rounds, a guest in the corridor, a guest by the
lifts, a guest walking to their room, a housekeeper in the linen room). Characters in rooms you
cannot see are neither drawn nor animated, and tick their behaviour at 4 Hz.

## Controls

**Touch (landscape):** left-thumb dynamic joystick (double-tap to lock run), right-thumb drag to
look, buttons for Run, Crouch, Jump (right thumb, directly above Run so the thumb rolls from one
to the other; Action moved to the outer arc to make room), Interact (contextual), Action, Items, Pause. Moving and looking at the same time
work while any button is held.
**Desktop:** WASD/arrows, mouse look (pointer lock), Shift run (Caps Lock toggles), C crouch,
Space jump, E interact, Esc pause.

## Tone & audio direction

Restrained, cinematic, adult. No gore focus. Since Phase 3 the hotel has a quiet, synthesised
soundscape (no recordings are downloaded): room tone everywhere, distant conversation in the
lobby, restaurant and bar, an extractor fan in the kitchen, occasional cutlery, glasses and pans
placed in the room, footsteps per floor (marble, carpet, wood, tile), door latches and swings,
the lift bell. Music (original only) is still planned.
