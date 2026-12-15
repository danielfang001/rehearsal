# Replica

Can the scenario builder make a map close to a real place, from what a player would tell it? Named after the
show, where Nathan has a full-size copy of the bar built for Kor to rehearse in.

Not built yet. This is the plan.

## Layout: real floor plans

Source: [CubiCasa5K](https://zenodo.org/records/2613548), 5,000 real home floor plans (mostly Finnish), each
with every room, wall, door, window and built-in fixture labelled (toilet, sink, stove, closet, sauna bench).
License CC BY-NC-SA 4.0. The download is one 5.5 GB zip; we read only the homes we need out of it.

For each home:
1. Read the labels into a reference: the rooms and their types, which rooms a door joins, which fixtures are
   in which room.
2. Write it up the way a player might describe their own home: "3-bedroom flat; the kitchen opens into the
   living room; the bathroom is off the hall; a balcony from the bedroom". Written only from the reference.
3. Give that to the game's builder, as a new scenario request.
4. A script compares the built map with the reference:
   - rooms: each real room matched to a built one of the same type
   - doors: each pair of rooms joined in the real home is joined on the map (walk from one to the other
     without crossing a third)
   - fixtures: each one on the map, in the matching room

Furniture drawn on the plans (beds, sofas, tables) is not in the labels, so the layout test doesn't score it.

## Objects: photos of real places

Source: the chosen photos of each place in replay (eval/replay/data/<case>/places/). Claude lists what is
visible in the photos (the reference). The builder gets the photos, as a player would give them. The script
checks each visible thing is on the map and can be used the way it really can (a fridge opens and holds food).

## Score

Per home or place: share of rooms, doors and fixtures (or objects) found, with every miss listed. A page at
/replica, like replay's.
