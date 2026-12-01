# Tanimundo

An original 2D sandbox farming and splicing game that runs in the browser — one HTML file, no build step, no dependencies.
Punch blocks, plant seeds, splice two seeds into a rarer block, build, and lock your world.

All art is drawn in code (pixel art), and all names, blocks and recipes are original.

> Status: **prototype.** Single-player in any browser, and **online multiplayer** with the included server (`server.js`, Node.js, no dependencies).

## Play alone (offline)

- **Easiest:** open `index.html` in a browser (Chrome, Edge or Firefox).
- **On GitHub Pages:** in the repo go to *Settings → Pages*, choose *Deploy from a branch*, branch `main`, folder `/ (root)`. The game will be at `https://<your-name>.github.io/<repo-name>/`. GitHub Pages only serves files, so this is single-player (see below for online).

Your progress is saved in the browser (localStorage), separately for each address you play from.

## Play online (multiplayer)

Install [Node.js](https://nodejs.org) 18 or newer, then in this folder run

```
node server.js
```

It prints a `localhost` address for this PC and a `LAN` address that phones and other PCs on the same Wi-Fi can open. Everyone who opens the game from that address plays together: the badge at the top right says **● Online · 2 here**.

Other options (`node server.js 3000` uses another port; `PORT` and `DATA_DIR` environment variables work too). Stop the server with **Ctrl + C** — it saves the worlds first.

### Free ways to play together over the internet

| Way | How | Good to know |
| --- | --- | --- |
| **Cloudflare Quick Tunnel** (from your PC) | Run `node server.js`, then in a second window `cloudflared tunnel --url http://localhost:8765` ([download cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/)). Share the `https://….trycloudflare.com` link it prints. | No account needed. For testing only; the link changes every time and stops when you close it. Your PC must stay on. |
| **GitHub Codespaces** | In the repo: *Code → Codespaces → Create codespace*. In its terminal run `node server.js`. In the *Ports* tab, right-click port 8765 → *Port visibility → Public*, then share that address. | Free 120 core-hours a month on a personal account. The codespace stops when idle; start it again from GitHub. |
| **Render** (free web service) | *New → Web Service*, connect the repo, start command `node server.js`. | Sleeps after 15 minutes without visitors and takes about a minute to wake up. The free plan has no permanent disk: online worlds are wiped when the server restarts (the first player who opens a world again uploads the copy saved in their browser). |

**GitHub Pages + a separate server:** open `https://<your-name>.github.io/<repo-name>/?server=<server address>`, for example `?server=my-tanimundo.onrender.com`.

### How online play works

- The first time a world is opened online, the copy in your browser becomes the online world. After that the server keeps it (`data/worlds/`). Your offline worlds are kept separately and never overwritten.
- Everyone in a world sees each other walk, punch, plant, build, emote and chat. `/who` lists the players, `/msg <name> <text>` whispers, `/bc <text>` shouts to every world, `/online` reconnects.
- **The server checks every change** before others see it: locked areas (Tanim Lock, area locks, admins, public), Private Doors, who may break or set up a lock, unbreakable blocks (Bedrock, Main Door), and how fast you edit. Rejected changes are undone and the item goes back to your backpack.
- Names are unique on a server. Each browser gets a secret key, so nobody else can use your player ID or your locks.
- If the connection drops, the game reconnects by itself (you cannot build until it is back).
- The server reads the block list from `index.html` when it starts, so restart it after you update the game.
- Not online yet: backpacks, gems and dropped items stay in each player's own browser (each player sees only their own drops), so trading and cheat protection for items come later.

## Controls

| Action | Keys |
| --- | --- |
| Move | A / D or ← / → |
| Jump | W, ↑ or Space |
| Climb ladders and vines | W / S |
| Drop through a platform | S |
| Punch / place / plant | Click (hold to repeat) |
| Pick an item | 1–0, or Shift + mouse wheel |
| Backpack | B (or drag the bar up) |
| Drop · Trash | Q (Shift + Q = all) · T |
| Use a door | E |
| Item info | I |
| Menu · Friends | M · F |
| Respawn | R |
| Zoom | mouse wheel, + / −, Z to reset |
| Chat · commands | Enter · / (try `/help`) |
| Who is here · reconnect | `/who` · `/online` (or click the online badge) |
| Developer panel | F2 or `/dev` |

Tip: hold the **Wrench** and click yourself to open your profile.

## Main features

- **Blocks in 6 generations (Gen 1–6).** Gen 1 is Dirt, Rock, Cave Background and Lava (Rarity 1). Splicing two seeds makes the next generation; a block's rarity is the sum of its two ingredients.
- **Farmables** (one per Gen 3–6): Sugarcane, Banana Plant, Coconut Palm, Rice Paddy — fast trees, 3–6 blocks per harvest, the best way to farm gems.
- **Breaking a block** gives seeds/blocks **or** gems, never both. Unripe trees take 15 punches; ripe trees are harvested with one.
- **Special blocks:** Water Bucket (pour or scoop water), Updraft Fan, Bounce Pad, Speed Pad, Ice, Mud, Spikes, Checkpoint, Doors, Signs, Gong (music), Balikbayan Box, Rain Cloud (weather), Vine, and more.
- **Locks:** Tanim Lock (whole world) and area locks; **Private Door** lets only people with access through.
- **The Tanimundo Kid:** an animated character (idle, walk, run, jump, hurt, attack, plant, sleep, dizzy, death, climb) with many faces.
- Achievements, levels and XP, a shop, chat with commands and emotes.
- **Online multiplayer** with `server.js`: shared worlds, other players, chat, whispers, shouts, popular worlds, and locks checked by the server.

The full block list with rarities and roles is in [`docs/block-generations.pdf`](docs/block-generations.pdf).

## Developer panel (F2)

For testing: add any block or seed, max out the backpack, fly through walls, god mode, speed ×2, click to teleport, gems and XP, ripen all trees, faster growth, **visitor mode** (act like a player without access), forced rain, debug info, and buttons for every face, emote and animation.

## Project files

```
index.html                       the whole game
server.js                        the game + multiplayer server (Node.js, no dependencies)
package.json                     lets hosts run it with "npm start"
data/                            online worlds and players (made by server.js, not in git)
tools/splice_kid_data.js         puts new character sprites into index.html
tools/blender/
  tanimundo_kid_build.py         builds the 3D character in Blender
  tanimundo_kid_sprites.py       renders it into the game's 32×32 sprite frames
art/blender/tanimundo-kid.blend  the 3D character model
art/renders/                     preview renders of the model
docs/block-generations.pdf       all blocks: Gen, rarity, recipes and roles
```

## Rebuilding the character sprites (optional)

Needs [Blender](https://www.blender.org) 4.2 or newer (made with 5.3) and Node.js.

```
blender --background --factory-startup --python tools/blender/tanimundo_kid_sprites.py -- tools/blender/tanimundo_kid_build.py build/sprites
node tools/splice_kid_data.js build/sprites/kid_data.js index.html
```

The first command poses and renders every animation frame and writes `build/sprites/kid_data.js` (plus a preview PNG); the second replaces the sprite block in `index.html`.
To rebuild only the 3D model and its preview renders (they are saved as `Tanimundo Kid - 3-4.png` and `Tanimundo Kid - front.png`):

```
blender --background --factory-startup --python tools/blender/tanimundo_kid_build.py -- art/blender/tanimundo-kid.blend art/renders
```

## License

No license has been chosen yet, so all rights are reserved by the author. Add a `LICENSE` file if you want others to be able to use or change the code.
