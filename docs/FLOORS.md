# Floors

A house with an upstairs, an office on the third floor, a basement.

## How a floor is stored

The map stays one grid of tiles. Each floor other than the ground floor is its own block of that grid, drawn
beside the ground floor, the way an architect's plan shows floors side by side (`Room.floors`, `state.Floor`):

- `x, y, w, h`: the block.
- `level`: 1 is above the ground floor, 2 above that, -1 a basement.
- `over`: the ground-floor tile under the block's top-left corner. So every tile of a floor knows which ground
  tile it's above (`Room.on_plan`).
- Plain tiles (`.`) inside a block are open air: nobody can stand there.
- Everything outside the blocks is the ground floor, the lawn and street included.

Positions stay `[x, y]` everywhere. Only the space rules and the browser know about floors.

## Stairs

Stairs are furniture of kind `stairs` with `link`: the id of the stairs at the other end. Path-finding treats the
two as joined (`world_map.links`), so "go to your old room" walks up the stairs. The builder's `add_stairs` puts
both ends at the same spot of the house.

## Sight and hearing

- Nobody sees through a floor (`world_map.sees`).
- Talk through a floor is never clear: at best fragments, and only from close above or below. The distance is
  measured as if both were on the same floor, plus `THROUGH_FLOOR` (6) tiles per floor between them.
- Noises (a TV) carry through floors the same way.
- Prompts say which floor someone is on: "Where: in the bedroom (upstairs)".

## In the browser

Taken from games that show several floors (The Sims, Project Zomboid, Dwarf Fortress):

- One floor at a time. Floor buttons under the people bar, top floor first, each with how many people are on
  it; Page Up and Page Down switch too.
- Switching keeps the camera over the same spot of the house, as if looking up or down.
- The view follows the player up and down the stairs.
- Open air on an upper floor shows the floor below, faded, as if looking down past the edge.
- The other floors are covered; clicks on them are ignored. In the builder, everything is shown.

## In the builder

`add_floor` grows the map east and reserves an empty block for the new floor, over the part of the ground floor
it covers (the whole building by default). Draw its rooms there with `draw_room` and `paint`, then join floors
with `add_stairs`. `look` lists the floors and the stairs.

## Example

`backend/scenarios/thanksgiving.json`: the upstairs (your old room, Priya's old room, a bathroom, a hallway) sits
over the living room and kitchen; the stairs go up from the living room. Leo starts upstairs.
