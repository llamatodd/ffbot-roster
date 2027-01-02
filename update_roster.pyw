import configparser
import json
from pathlib import Path
import csv
import datetime
import re
import sys

# When double-clicked as a .pyw file, Windows runs this with pythonw.exe,
# which has no console -- sys.stdout/sys.stderr are None, and any print()
# would crash. Redirect them to the log file instead so the script behaves
# the same whether it's run quietly (.pyw) or from a console (.py/.bat).
if sys.stdout is None or sys.stderr is None:
    _log_path = Path(__file__).resolve().parent / "roster_update.log"
    _log_file = open(_log_path, "a", encoding="utf-8")
    sys.stdout = _log_file
    sys.stderr = _log_file

# Load character metadata
character_data = {}
try:
    with open('character_list.csv', 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            name = row['Name'].strip()
            if name:
                norm1 = name.lower()
                norm2 = name.lower().replace(' ', '')
                norm3 = name.lower().replace(' ', '').replace('x2', 'x 2')
                character_data[norm1] = row
                character_data[norm2] = row
                character_data[norm3] = row
    print(f"Loaded {len(character_data)} character entries")
except Exception as e:
    print("Could not load character_list.csv:", e)

def parse_godot_array(value_str):
    """Convert a Godot INI array string like ["Juggernaut", "Pumice Stone", ""]
    into a Python list, filtering out empty strings."""
    import ast
    try:
        # Godot arrays are valid Python list literals
        result = ast.literal_eval(value_str.strip())
        if isinstance(result, list):
            return [str(v).strip() for v in result]
    except Exception:
        pass
    return []

def parse_ffbot_ini(ini_path):
    config = configparser.ConfigParser()
    config.read(ini_path, encoding='utf-8')
    
    players = []
    for section in config.sections():
        if section.lower() in ['metadata']:
            continue
        player = {'username': section}
        for key, value in config.items(section):
            # Parse Godot array strings (sub6mat keys) into real Python lists
            if value.strip().startswith('['):
                player[key] = parse_godot_array(value)
            else:
                player[key] = value
        
        if 'unit' in player:
            unit_name = player['unit'].strip().strip('"')
            player['unit'] = unit_name
            norm1 = unit_name.lower()
            norm2 = unit_name.lower().replace(' ', '')
            norm3 = unit_name.lower().replace(' ', '').replace('x2', 'x 2')
            if norm1 in character_data:
                char = character_data[norm1]
            elif norm2 in character_data:
                char = character_data[norm2]
            elif norm3 in character_data:
                char = character_data[norm3]
            else:
                char = {}
            player['role'] = char.get('Role', '')
            player['spe'] = char.get('Speed', '')
            player['specialty'] = char.get('Specialty', '')
            player['description'] = char.get('Description', '')
            player['stats'] = char.get('Stats', '')
        
        players.append(player)
    return players

def load_hired(hire_path, players):
    """Attach each player's hired heroes (from hire.ini, next to the save file).
    hire.ini also lists jobs (Warrior, Bard...), so only names in the CSV count."""
    if not hire_path.exists():
        print(f"hire.ini not found at {hire_path} - falling back to full-collection check")
        return
    cfg = configparser.ConfigParser(strict=False, interpolation=None)
    cfg.read(hire_path, encoding='utf-8')
    for p in players:
        if not cfg.has_section(p['username']):
            continue
        hired = []
        for key, value in cfg.items(p['username']):
            row = character_data.get(key.strip().strip('"').lower())
            if row and value.strip().lower() in ('true', '1'):
                hired.append(row['Name'].strip())
        p['hired'] = hired

def assign_ranks(players):
    def awk_value(p):
        try:
            return float(p.get('awakeningexp', 0) or 0)
        except (TypeError, ValueError):
            return 0.0

    ranked = sorted(players, key=awk_value, reverse=True)
    rank = 0
    last_value = None
    seen = 0
    for p in ranked:
        seen += 1
        value = awk_value(p)
        if last_value is None or value != last_value:
            rank = seen
            last_value = value
        p['rank'] = rank
    return players

def generate_html(players, recordcycle=1, season=7, licenses=()):
    # Every collectible hero in the CSV counts toward the collection total, so
    # adding a hero to character_list.csv is all that's needed when one is released.
    collection_total = len({r['Name'].strip().lower() for r in character_data.values()
                            if (r.get('Collectible') or 'Yes').strip() != 'No'})
    last_updated = datetime.datetime.now().strftime("%B %d, %Y at %I:%M %p")
    
    html = '''<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>FFBOT Roster</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Press+Start+2P&display=swap" rel="stylesheet">
    <style>
        body { font-family: Arial, sans-serif; background: #1a1a2e; color: #eee; margin: 0; padding: 20px; }
        h1 { text-align: center; color: #00ffcc; font-family: 'Press Start 2P', monospace; font-size: 26px; letter-spacing: 2px; text-shadow: 3px 3px 0 #0a4a3d, 0 0 24px rgba(0,255,204,0.35); margin-bottom: 0; }
        .title-divider { height: 4px; max-width: 280px; margin: 14px auto 10px; background: repeating-linear-gradient(90deg, #00ffcc 0 8px, transparent 8px 16px); border-radius: 2px; }
        #lastUpdated { text-align:center; color:#888; margin: 0 0 6px 0; font-size: 14px; }
        .twitch-credit { color: #9146FF; text-decoration: none; font-size: 13px; font-weight: bold; display: inline-flex; align-items: center; gap: 5px; }
        .twitch-credit:hover { text-decoration: underline; color: #b27bff; }
        .sprite-row { display: inline-flex; align-items: center; gap: 6px; flex-wrap: wrap; justify-content: center; }
        .hero-sprite { width: 32px; height: 32px; object-fit: contain; image-rendering: pixelated; background: #0f1621; border-radius: 4px; }
        #search { width: 100%; max-width: 600px; margin: 20px auto; display: block; padding: 12px; font-size: 18px; border-radius: 8px; border: none; }
        .player-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 16px; max-width: 1400px; margin: 0 auto; }
        .player-card { background: #16213e; border-radius: 12px; overflow: hidden; cursor: pointer; transition: all 0.2s; border: 2px solid transparent; }
        .player-card:hover { transform: scale(1.03); }
        .player-card.rank-top10 { border-color: #ffd700; box-shadow: 0 0 12px rgba(255,215,0,0.3); }
        .player-card.rank-top20 { border-color: #9fb8d9; box-shadow: 0 0 8px rgba(159,184,217,0.2); }
        .rank-badge { position: absolute; top: 8px; left: 8px; display: inline-flex; align-items: center; gap: 3px; padding: 3px 6px; border-radius: 5px; font-size: 11px; font-family: 'Press Start 2P', monospace; }
        .rank-badge-gold { background: linear-gradient(135deg, #ffe066, #d4a017); color: #3d2b00; }
        .rank-badge-gold::before { content: "🥇"; font-family: Arial, sans-serif; }
        .rank-badge-silver { background: linear-gradient(135deg, #e8e8e8, #b0b0b0); color: #2b2b2b; }
        .rank-badge-silver::before { content: "🥈"; font-family: Arial, sans-serif; }
        .rank-badge-bronze { background: linear-gradient(135deg, #d99a5b, #a86328); color: #2b1500; }
        .rank-badge-bronze::before { content: "🥉"; font-family: Arial, sans-serif; }
        .rank-badge-standard { background: rgba(255,255,255,0.12); color: #fff; }
        .portrait { height: 160px; background-size: contain; background-position: center; background-repeat: no-repeat; background-color: #0f1621; image-rendering: pixelated; }
        .modal { display: none; position: fixed; top: 0; left: 0; width: 100%; height: 100%; background: rgba(0,0,0,0.95); z-index: 1000; }
        .modal-content { background: #16213e; max-width: 950px; margin: 40px auto; padding: 25px; border-radius: 12px; max-height: 90vh; overflow-y: auto; position: relative; }
        .char-card { display: flex; gap: 16px; background: #1e2a5e; padding: 14px; border-radius: 10px; margin-bottom: 14px; align-items: flex-start; position: relative; overflow: hidden; }
        .char-portrait-wrap { position: relative; flex-shrink: 0; }
        .char-portrait { width: 64px; height: 64px; background-size: contain; background-position: center; background-repeat: no-repeat; background-color: #0f1621; border: 2px solid #2a3a6e; border-radius: 8px; image-rendering: pixelated; }
        .char-info { flex: 1; z-index: 1; min-width: 0; }
        .pixel-font { font-family: 'Press Start 2P', monospace; letter-spacing: 0.5px; }
        .char-name { font-size: 13px; }
        .filter-btn { margin-right: 8px; padding: 6px 12px; border: none; border-radius: 6px; cursor: pointer; background: #334466; color: white; display: inline-flex; align-items: center; gap: 4px; font-family: inherit; font-size: 14px; }
        .filter-btn.active { background: #00ffcc; color: #1a1a2e; font-weight: bold; }
        .lv-badge { position: absolute; bottom: -8px; left: -6px; background: #00ffcc; color: #04342c; font-size: 11px; padding: 3px 6px; border-radius: 4px; border: 2px solid #1e2a5e; white-space: nowrap; }
        .role-badge { font-size: 15px; padding: 2px 8px; border-radius: 4px; flex-shrink: 0; margin-left: 8px; display: inline-flex; align-items: center; gap: 4px; }
        .role-badge-dps { background: rgba(255,102,102,0.18); color: #ff8a8a; }
        .role-badge-dps::before   { content: "⚔️"; font-family: Arial, sans-serif; }
        .role-badge-tank { background: rgba(102,170,255,0.18); color: #8cc0ff; }
        .role-badge-tank::before { content: "🛡️"; font-family: Arial, sans-serif; }
        .role-badge-healer { background: rgba(102,255,153,0.18); color: #8affb8; }
        .role-badge-healer::before { content: "+"; color: #66ff99; font-weight: bold; font-family: Arial, sans-serif; }
        .role-badge-support { background: rgba(204,153,255,0.18); color: #d6b3ff; }
        .role-badge-support::before { content: "🛠️"; font-family: Arial, sans-serif; }
        .role-badge-lg { position: absolute; top: 8px; right: 8px; font-size: 14px; font-weight: bold; padding: 4px 9px; border-radius: 6px; border: 2px solid #16213e; display: inline-flex; align-items: center; gap: 4px; }
        .char-card::before {
            content: "";
            position: absolute;
            bottom: 0;
            right: -82px;
            width: 320px;                  /* 2x the original 160px */
            height: 200px;                 /* half of 320 = only top half visible */
            background-image: var(--char-img);
            background-repeat: no-repeat;
            background-size: 320px 320px;  /* the "full" 2x-scaled image */
            background-position: top right;
            image-rendering: pixelated;
            opacity: 0.1;
            z-index: 0;
            pointer-events: none;

        }
        .awakening.unlearned { color: #888; opacity: 0.75; }
        .awakening-pips { display: flex; gap: 6px; margin-top: 12px; }
        .awakening-pip { flex: 1; border-radius: 6px; padding: 6px; text-align: center; min-width: 0; }
        .awakening-pip.unlocked { background: rgba(0,255,204,0.12); }
        .awakening-pip.locked { background: rgba(255,255,255,0.06); }
        .pip-threshold { font-size: 10px; }
        .awakening-pip.unlocked .pip-threshold { color: #66ffd9; }
        .awakening-pip.locked .pip-threshold { color: #777; }
        .pip-value { font-size: 12px; margin-top: 3px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .awakening-pip.unlocked .pip-value { color: #d6fff3; }
        .awakening-pip.locked .pip-value { color: #888; }
        .portrait-wrap { position: relative; }
        .asc-badge { position: absolute; bottom: -8px; left: 12px; background: #00ffcc; color: #04342c; font-size: 11px; padding: 3px 6px; border-radius: 4px; border: 2px solid #16213e; white-space: nowrap; }
        .player-name { font-size: 14px; }
        .active-tag { font-size: 10px; background: rgba(255,204,0,0.18); color: #ffdb4d; padding: 2px 5px; border-radius: 4px; margin-left: 4px; vertical-align: 1px; }
        .awk-stat { font-size: 13px; color: #ffcc00; margin-top: 10px; }
        .stat-caption { font-size: 11px; color: #777; text-transform: uppercase; letter-spacing: 0.5px; margin: 10px 0 6px; }
        .wins-line { font-size: 12px; color: #777; margin-top: 10px; }
        .materia-strip { background: rgba(147,130,255,0.08); border-top: 1px solid rgba(147,130,255,0.2); padding: 6px 14px; display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }
        
    </style>
</head>
<body>
    <h1>FFBOT Player Roster</h1>
    <div class="title-divider"></div>
    <div style="display:flex;align-items:center;justify-content:center;gap:18px;flex-wrap:wrap;margin-bottom:18px;">
        <span id="spriteRowLeft" class="sprite-row"></span>
        <div style="text-align:center;">
            <p id="lastUpdated" style="margin:0;">Last Updated: ''' + last_updated + '''</p>
            <p style="margin:6px 0 0;">
                <a href="https://twitch.tv/llamatodd" target="_blank" class="twitch-credit">
                    <span style="font-family:Arial,sans-serif;">📺</span> Roster by llamatodd &middot; twitch.tv/llamatodd
                </a>
            </p>
        </div>
        <span id="spriteRowRight" class="sprite-row"></span>
    </div>
        <p style="text-align:center;margin:16px 0 0;"><a href="builds.html" style="display:inline-block;background:#00ffcc;color:#1a1a2e;font-weight:bold;text-decoration:none;padding:10px 18px;border-radius:8px;">Find the best build for your character</a></p>
    <input type="text" id="search" placeholder="Search by username..." onkeyup="filterPlayers()">
    <div style="text-align:center;margin-bottom:16px;">
        <button id="sortBtn_rank" onclick="sortPlayers('rank')" class="filter-btn player-sort-btn">Rank</button>
        <button id="sortBtn_az" onclick="sortPlayers('az')" class="filter-btn player-sort-btn">A-Z</button>
        <button id="sortBtn_za" onclick="sortPlayers('za')" class="filter-btn player-sort-btn">Z-A</button>
    </div>

    <div class="player-grid" id="playerGrid"></div>

    <div id="modal" class="modal">
        <div class="modal-content" id="modalContent"></div>
    </div>

    <script>
        const players = ''' + json.dumps(players, ensure_ascii=False) + ''';
        const characterData = ''' + json.dumps(character_data, ensure_ascii=False) + ''';

        // Materia upgrade lists — from tiertracker.gd
        // Which Materia are upgradeable depends on recordcycle (global NG+ level)
        // (Season 7 lists; Season 6 used the same schedule minus the new Materia)
        const MATERIA_LIST_VANILLA = ["Red Soul", "Mystic Soul", "First Strike", "Energetic", "Essence", "Crystal Bless", "Guardian", "Safety", "Cleanse", "Break Action", "Lifestream", "Elemental", "Drain", "Aspir", "Blizzard Mastery", "Fire Mastery", "Wind Blessing", "Shield Mastery", "Area Control", "Divine Favour", "Limit Breaker", "Whisper"];
        const MATERIA_UNLOCK_1 = ["", "Bodytemp", "Stealth", "Mug", "Auto Haste", "Second Strike", "Power Surge", "Rampant", "Phantom", "Medic", "Sentinel", "Shout", "Loyal", "Tower", "Momentum", "Opener", "Rebellion", "Commando", "Nature", "Critical", "Reassemble", "Stunning", "Astral Hit", "Pumice Stone", "Shirk", "Transform", "Honour", "Keen Eye", "Crusher", "Professional", "Protector", "Charge", "Planet Song", "Piracy", "Warcry", "Twisted Hero", "Paralysis", "Time Limit", "Darkness", "Ninja", "Thievery", "Fighting Spirit", "Temperance", "Final Spell", "Pivot", "Ancient Lineage", "Mist Sanctum", "Sting", "Assassin", "Rally", "Branded", "Dark Bow", "Manaburn", "Stone Breaker", "Mystic", "Spirit March", "Divine Prayer", "Sleep Mastery", "Magic Tune", "Overcrit", "Gunblade", "Power Soul", "High Gear", "Mist Charge", "Wound", "Recharge", "Supportive", "Battle Doc", "Gestalt", "Resonance", "Hide", "Spirit Surge", "Aegis", "Blood Strike", "Acceptance", "Venom", "Pilgrimage", "High Tide", "True Retainer", "Wisdom", "Anger", "Chaos Path", "Deathblow", "Fallen Knight", "Flash", "Lionheart", "Healthy", "Tempo", "Ingenious", "Inner Focus", "Thunder Action", "Quick Think", "Burmecian Rage", "Ravager", "Holy Mastery", "Finesse", "Magic Mastery", "Fate Coin", "Maternal", "Affinity", "Spiritual", "Guardian Mog"];
        const MATERIA_UNLOCK_2 = ["", "Jump Mastery", "Libra", "Dreamer", "Cpr", "Bird Killer", "Guidance", "Anti Tank", "", "High Motion", "Battery", "Fury", "Triage", "Presence", "", "Provoke", "", "Stagger", "Wrecker", "Subclinical", "Petrify Mastery", "", "Death Sentence", "", "", "Fencing", "Unsung Hero", "", "Juggernaut", "Repletion", "", "Boost", "", "Corruption", "", "Sacrifice", "", "Vagrant", "Divine Hymn", "Battle Cry", "Artema", "Death Embrace", "Spirit Break", "Rage", "Delay", "", "Planet Voice", "", "Chariot", "", "Mp Pool", "", "Break Mastery", "", "Second Gear", "", "Buddy Bond", "", "Smirk", "Shieldtaker", "", "", "Low Profile", "Flare", "Ex Soldier", "Punisher", "Empress", "Weather Mastery", "", "Booyaka", "", "Relentless", "", "", "Hades", "", "Kind Soul", "", "Counter", "", "Primal Roar", "", "Saboteur", "Adrenaline", "Inner Release", "", "Gospel", "", "Alexandria Gleam", "", "The Best", "Overheal", "Magical", "", "Slow Cook", "", "Pandemona Junction", "", "Synergist", "", "Physical", ""];
        const RECORDCYCLE = ''' + json.dumps(recordcycle) + ''';
        const SEASON = ''' + json.dumps(season) + ''';
        const LICENSES = new Set(''' + json.dumps(list(licenses), ensure_ascii=False) + ''');
        const COLLECTION_TOTAL = ''' + json.dumps(collection_total) + ''';

        function buildUpgradeableSet(recordcycle) {
            const upgradeable = new Set(MATERIA_LIST_VANILLA);
            for (let i = 0; i < recordcycle && i < MATERIA_UNLOCK_1.length; i++) {
                if (MATERIA_UNLOCK_1[i]) upgradeable.add(MATERIA_UNLOCK_1[i]);
                if (MATERIA_UNLOCK_2[i]) upgradeable.add(MATERIA_UNLOCK_2[i]);
            }
            return upgradeable;
        }
        const UPGRADEABLE_MATERIA = buildUpgradeableSet(RECORDCYCLE);
        const SUB_TYPE_VERB = {"0":"none","a":"Aggro","b":"Accuracy","c":"Evasion","d":"Echo","e":"Overdrive","f":"Burst Chance","g":"Critical","h":"Damage Cap","i":"Added Damage","j":"Dot Boost"};
        const SUB_TYPE      = {"0":"none","a":"agr","b":"acc","c":"eva","d":"ech","e":"ove","f":"bch","g":"crt","h":"cap","i":"add","j":"dot"};
        const SUB_TIER      = {
            "agr": SEASON >= 7
                ? {"0":0,"1":40,"2":45,"3":50,"4":65,"5":70,"6":75,"7":85,"8":95,"9":100}
                : {"0":0,"1":2,"2":3,"3":4,"4":6,"5":8,"6":10,"7":12,"8":14,"9":16},
            "acc":{"0":0,"1":1,"2":2,"3":3,"4":4,"5":5,"6":6,"7":7,"8":8,"9":9},
            "eva":{"0":0,"1":1,"2":2,"3":3,"4":4,"5":5,"6":6,"7":7,"8":8,"9":9},
            "ech":{"0":0,"1":1,"2":1,"3":2,"4":2,"5":3,"6":3,"7":4,"8":4,"9":5},
            "ove":{"0":0,"1":1,"2":1,"3":1,"4":2,"5":2,"6":2,"7":2,"8":2,"9":3},
            "bch":{"0":0,"1":1,"2":2,"3":4,"4":6,"5":8,"6":10,"7":11,"8":12,"9":13},
            "crt":{"0":0,"1":1,"2":2,"3":3,"4":4,"5":5,"6":6,"7":7,"8":8,"9":9},
            "cap":{"0":0,"1":2,"2":3,"3":6,"4":9,"5":14,"6":18,"7":23,"8":28,"9":33},
            "add":{"0":0,"1":2,"2":3,"3":4,"4":6,"5":6,"6":7,"7":9,"8":11,"9":12},
            "dot":{"0":0,"1":1,"2":1,"3":1,"4":1,"5":1,"6":2,"7":2,"8":2,"9":3},
            "none":{"0":0,"1":0,"2":0,"3":0,"4":0,"5":0,"6":0,"7":0,"8":0,"9":0}
        };

        function decodeSubstats(subVals, subTypes, slotIndex) {
            const start = slotIndex * 3;
            const results = [];
            for (let i = 0; i < 3; i++) {
                const t = subTypes[start + i] || '0';
                const v = subVals[start + i] || '0';
                if (t === '0') continue;
                const statKey  = SUB_TYPE[t]      || 'none';
                const statName = SUB_TYPE_VERB[t] || 'none';
                if (statName === 'none') continue;
                const value   = (SUB_TIER[statKey]  || {})['0'] !== undefined ? (SUB_TIER[statKey][v] ?? 0) : 0;
                const maxVal  = (SUB_TIER[statKey]  || {})['9'] ?? 0;
                results.push({ stat: statName, value, maxed: value === maxVal && maxVal > 0 });
            }
            return results;
        }

        // ---- Save-key helpers -------------------------------------------------
        // Keys look like  sub7matTidus  or  "sub7matSquall Space"  (literal quotes).
        // Always match the full hero name: prefix matching mixes up heroes such as
        // Squall / Squall Space or Cloud / Cloud Ac.
        function normKey(k) {
            return String(k).toLowerCase().replace(/["']/g, '').replace(/ /g, '');
        }
        function heroValue(p, prefix, hero) {
            const want = normKey(prefix + hero);
            const key = Object.keys(p).find(k => normKey(k) === want);
            return key === undefined ? undefined : p[key];
        }
        // Materia for the current season as [{slot, name}], slots M1-M6.
        // Slot numbers are kept so substats still line up when a slot is empty.
        function heroMateria(p, hero) {
            const arr = heroValue(p, `sub${SEASON}mat`, hero);
            if (!Array.isArray(arr)) return [];
            return arr.slice(0, 6)
                .map((m, slot) => ({ slot, name: (m || '').toString().replace(/["']/g, '').trim() }))
                .filter(m => m.name !== '');
        }
        function heroSubs(p, prefix, hero) {
            return (heroValue(p, prefix, hero) || '').toString().replace(/["']/g, '').padEnd(21, '0');
        }
        function heroTalent(info) {
            return info && info.Talent && LICENSES.has('Talent ' + info.Name.trim()) ? info.Talent : '';
        }
        function talentHtml(text) {
            return text ? `<div style="font-size:12px;margin-top:8px;color:#8fe3c8;"><strong>Talent:</strong> ${text}</div>` : '';
        }
        function materiaHtml(p, materia, subVals, subTypes) {
            if (!materia || materia.length === 0) return '';
            const suffix = SEASON >= 7 ? SEASON : '';
            const upgrades = parseInt(p['upgrade' + suffix] || 0);
            const legends  = parseInt(p['legend' + suffix] || 0);
            return `<div style="margin-top:8px;">
                <div style="font-size:11px;color:#888;text-transform:uppercase;letter-spacing:0.5px;margin-bottom:6px;">Season ${SEASON} Materia
                    ${upgrades > 0 ? `<span style="margin-left:8px;background:rgba(0,200,255,0.15);color:#00c8ff;padding:1px 6px;border-radius:4px;font-size:10px;">🔼 ${upgrades} Upgrade${upgrades > 1 ? 's' : ''}</span>` : ''}
                    ${legends > 0 ? `<span style="margin-left:4px;background:rgba(255,170,0,0.15);color:#ffaa00;padding:1px 6px;border-radius:4px;font-size:10px;">✦ ${legends} Legend${legends > 1 ? 's' : ''}</span>` : ''}
                </div>
                ${materia.map(m => {
                    const subs = decodeSubstats(subVals, subTypes, m.slot);
                    const upgradeBadge = UPGRADEABLE_MATERIA.has(m.name) ? `<span style="font-size:10px;background:rgba(0,200,255,0.12);color:#00c8ff;padding:1px 5px;border-radius:3px;margin-left:4px;">🔼</span>` : '';
                    const subHtml = subs.length > 0
                        ? subs.map(s => `<span style="font-size:11px;${s.maxed ? 'color:#ffaa00;font-weight:bold;' : 'color:#ccc;'}">${s.stat} +${s.value}${s.maxed ? ' ★' : ''}</span>`).join(' &nbsp;·&nbsp; ')
                        : '<span style="font-size:11px;color:#555;">no substats</span>';
                    return `<div style="margin-bottom:5px;">
                        <span style="font-size:12px;background:rgba(147,130,255,0.18);color:#b8a9ff;padding:2px 7px;border-radius:4px;border:1px solid rgba(147,130,255,0.3);">M${m.slot + 1}: ${m.name}</span>${upgradeBadge}
                        <span style="margin-left:6px;">${subHtml}</span>
                    </div>`;
                }).join('')}
            </div>`;
        }

        let currentPlayer = null;
        let currentCharacters = [];
        let currentFilter = 'all';
        let currentSortAlpha = 'asc';
        let currentSortLevel = 'desc';

        let currentPlayerSort = 'rank';

        function sortPlayers(type) {
            currentPlayerSort = type;
            filterPlayers();
        }

        function filterPlayers() {
            const term = document.getElementById('search').value.toLowerCase();
            const grid = document.getElementById('playerGrid');
            grid.innerHTML = '';

            let list = players.filter(p => p.username.toLowerCase().includes(term));

            if (currentPlayerSort === 'rank') {
                list = [...list].sort((a, b) => (a.rank || 999999) - (b.rank || 999999));
            } else if (currentPlayerSort === 'az') {
                list = [...list].sort((a, b) => a.username.localeCompare(b.username));
            } else if (currentPlayerSort === 'za') {
                list = [...list].sort((a, b) => b.username.localeCompare(a.username));
            }

            list.forEach(p => {
                    const card = document.createElement('div');
                    const tierClass = p.rank <= 10 ? 'rank-top10' : p.rank <= 20 ? 'rank-top20' : '';
                    card.className = `player-card ${tierClass}`.trim();
                    const roleClass = (p.role || '').toLowerCase().includes('dps') ? 'dps' : (p.role || '').toLowerCase().includes('tank') ? 'tank' : (p.role || '').toLowerCase().includes('healer') ? 'healer' : (p.role || '').toLowerCase().includes('support') ? 'support' : '';
                    const rankClass = p.rank === 1 ? 'rank-badge-gold' : p.rank === 2 ? 'rank-badge-silver' : p.rank === 3 ? 'rank-badge-bronze' : 'rank-badge-standard';

                    // Look up Materia for this player's active hero
                    const cardMateria = heroMateria(p, p.unit || '');

                    card.innerHTML = `
                        <div class="portrait-wrap">
                            <div class="portrait" style="background-image:url('portrait/${encodeURIComponent((p.unit || 'Unknown').replace(/["']/g, '').trim())}.png')"></div>
                            <div class="rank-badge ${rankClass}">#${p.rank || '?'}</div>
                            <div class="asc-badge pixel-font">ASC ${p.ascension || 0}</div>
                            ${p.role ? `<div class="role-badge-lg role-badge-${roleClass}">${p.role}</div>` : ''}
                        </div>
                        <div style="padding:16px 16px 12px;">
                            <div class="pixel-font player-name">${p.username}</div>
                            <div style="font-size:15px;color:#eee;margin-top:6px;font-weight:bold;">${p.unit || 'N/A'} <span class="active-tag pixel-font">ACTIVE</span></div>
                            <div style="font-size:12px;color:#aaa;margin-top:4px;">Collection ${p.collection || 0}/${COLLECTION_TOTAL} &nbsp;|&nbsp; ⭐ ${getMastered(p)} Mastered <span style="color:#666;">(${Math.max(0, COLLECTION_TOTAL - getMastered(p))} left)</span></div>

                            <div class="awk-stat pixel-font">AWAKENING ${p.awakeningexp || 0}%</div>

                            <div class="stat-caption">Stats (post-ascension)</div>
                            <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;font-size:14px;">
                                <div><strong style="${(p.preferedstat || '').toString().toLowerCase().includes('atk') ? 'color:#ffcc00;font-weight:bold' : ''}">ATK: ${p.atk || 0}</strong></div>
                                <div><strong style="${(p.preferedstat || '').toString().toLowerCase().includes('mag') ? 'color:#ffcc00;font-weight:bold' : ''}">MAG: ${p.mag || 0}</strong></div>
                                <div><strong style="${(p.preferedstat || '').toString().toLowerCase().includes('spi') ? 'color:#ffcc00;font-weight:bold' : ''}">SPI: ${p.spi || 0}</strong></div>
                                <div><strong style="${(p.preferedstat || '').toString().toLowerCase().includes('hp') ? 'color:#ffcc00;font-weight:bold' : ''}">HP: ${p.hp || 0}</strong></div>
                            </div>

                            <div class="wins-line">${parseInt(p.wins || 0).toLocaleString()} wins</div>
                        </div>
                        ${cardMateria.length > 0 ? `
                        <div class="materia-strip">
                            ${cardMateria.map((m, i) => `<span style="font-size:10px;color:#b8a9ff;">M${m.slot + 1}: ${m.name}</span>${i < cardMateria.length - 1 ? '<span style="color:#444;">·</span>' : ''}`).join('')}
                        </div>` : ''}
                    `;
                    card.onclick = () => showDetails(p);
                    grid.appendChild(card);
            });

            document.querySelectorAll('.player-sort-btn').forEach(btn => btn.classList.remove('active'));
            const activeBtn = document.getElementById('sortBtn_' + currentPlayerSort);
            if (activeBtn) activeBtn.classList.add('active');
        }

        function showDetails(p) {
            console.log("showDetails called for:", p.username);
            currentPlayer = p;
            charSearchTerm = '';
            let characters = [];

            Object.keys(p).forEach(rawKey => {
                let key = rawKey.toString().toLowerCase();
                if (key.includes('awakeninglv')) {
                    let rawName = rawKey.replace(/awakeninglv/i, '').trim();
                    rawName = rawName.replace(/^["']|["']$/g, '').trim();
                    let normName = rawName.toLowerCase();
                    let normNoSpace = normName.replace(/ /g, '');
                    
                    let displayName = rawName.split(' ').map(word => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase()).join(' ');
                    
                    const level = parseInt(p[rawKey]) || 0;
                    
                    const charInfo = characterData[normName] || characterData[normNoSpace] || {};
                    
                    characters.push({
                        name: rawName,
                        displayName: displayName,
                        level: level,
                        materia: heroMateria(p, rawName),
                        subVals: heroSubs(p, `sub${SEASON}`, rawName),
                        subTypes: heroSubs(p, `sub${SEASON}type`, rawName),
                        talent: heroTalent(charInfo),
                        awakening1: charInfo.Awakening1 || charInfo.awakening1 || '',
                        awakening2: charInfo.Awakening2 || charInfo.awakening2 || '',
                        awakening3: charInfo.Awakening3 || charInfo.awakening3 || '',
                        spe: charInfo.Speed || charInfo.speed || '',
                        specialty: charInfo.Specialty || charInfo.specialty || '',
                        description: charInfo.Description || charInfo.description || '',
                        role: charInfo.Role || '',
                        stats: charInfo.Stats || ''
                    });
                }
            });

            currentCharacters = characters;
            window.originalCharacters = [...characters];

            // Add recruited heroes that have no level data yet. hire.ini tells us exactly
            // who was hired; without it, only a full collection proves it.
            const hired = Array.isArray(p.hired) ? new Set(p.hired.map(normKey)) : null;
            const collectionFull = parseInt(p.collection || 0) >= COLLECTION_TOTAL;
            if (hired || collectionFull) {
                const trackedNames = new Set(characters.map(c => c.name.toLowerCase().replace(/ /g, '')));
                const supplemented = new Set(); // prevent duplicate CSV entries from both index keys
                Object.entries(characterData).forEach(([key, charInfo]) => {
                    const name = (charInfo.Name || charInfo.name || '').trim();
                    if (!name) return;
                    if ((charInfo.Collectible || 'Yes') === 'No') return;
                    const normNoSpace = name.toLowerCase().replace(/ /g, '');
                    if (trackedNames.has(normNoSpace)) return;   // already has game data
                    if (hired && !hired.has(normNoSpace)) return;
                    if (supplemented.has(normNoSpace)) return;   // already added in this loop
                    supplemented.add(normNoSpace);
                    const displayName = name.split(' ').map(w => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase()).join(' ');
                    characters.push({
                        name: name.toLowerCase(),
                        displayName,
                        level: 0,
                        talent: heroTalent(charInfo),
                        awakening1: charInfo.Awakening1 || charInfo.awakening1 || '',
                        awakening2: charInfo.Awakening2 || charInfo.awakening2 || '',
                        awakening3: charInfo.Awakening3 || charInfo.awakening3 || '',
                        spe: charInfo.Speed || charInfo.speed || '',
                        specialty: charInfo.Specialty || charInfo.specialty || '',
                        description: charInfo.Description || charInfo.description || '',
                        role: charInfo.Role || '',
                        stats: charInfo.Stats || '',
                        recruitedNotLeveled: true
                    });
                });
                currentCharacters = characters;
                window.originalCharacters = [...characters];
            }

            console.log("Characters found:", characters.length);
            openModal(p);
        }

        function awakeningPip(level, threshold, name) {
            if (level >= threshold) {
                return `<div class="awakening-pip unlocked">
                    <div class="pip-threshold pixel-font">W${threshold}</div>
                    <div class="pip-value" title="${name || '???'}">${name || '???'}</div>
                </div>`;
            }
            const remaining = threshold - level;
            return `<div class="awakening-pip locked">
                <div class="pip-threshold pixel-font">W${threshold}</div>
                <div class="pip-value">🔒 ${remaining} to go</div>
            </div>`;
        }

        let charSearchTerm = '';

        function charSearch(val) {
            charSearchTerm = val.toLowerCase();
            renderCharGrid();
        }

        function renderCharacterGrid(filter) {
            console.log("Rendering grid with filter:", filter);
            currentFilter = filter;

            // Only rebuild the full controls section if this is a full re-render
            // (i.e. called from showDetails or a sort/filter button, not from charSearch)
            const controlsEl = document.getElementById('charControls');
            if (!controlsEl) return;

            controlsEl.innerHTML = `
                <input
                    id="charSearchInput"
                    type="text"
                    value="${charSearchTerm.replace(/"/g,'&quot;')}"
                    placeholder="Search by name, specialty, description, materia..."
                    oninput="charSearch(this.value)"
                    style="width:100%;box-sizing:border-box;padding:8px 12px;border-radius:6px;border:1px solid #334466;background:#0f1621;color:#eee;font-size:13px;font-family:inherit;margin-bottom:8px;"
                >
                <div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:15px;">
                    <button onclick="renderCharacterGrid('all')" class="filter-btn ${filter==='all'?'active':''}">All</button>
                    <button onclick="renderCharacterGrid('dps')" class="role-badge-dps filter-btn ${filter==='dps'?'active':''}">DPS</button>
                    <button onclick="renderCharacterGrid('tank')" class="role-badge-tank filter-btn ${filter==='tank'?'active':''}">Tank</button>
                    <button onclick="renderCharacterGrid('healer')" class="role-badge-healer filter-btn ${filter==='healer'?'active':''}">Healer</button>
                    <button onclick="renderCharacterGrid('support')" class="role-badge-support filter-btn ${filter==='support'?'active':''}">Support</button>
                    <button onclick="toggleSort('alpha')" id="alphaBtn" class="filter-btn ${window.currentSortMode==='alpha'?'active':''}">${window.currentSortAlpha==='desc'?'Z-A':'A-Z'}</button>
                    <button onclick="toggleSort('level')" id="levelBtn" class="filter-btn ${window.currentSortMode==='level'?'active':''}">${window.currentSortLevel==='asc'?'Low-Hi':'Hi-Low'}</button>
                    <button onclick="toggleSort('levelup')" id="levelupBtn" class="filter-btn ${window.currentSortMode==='levelup'?'active':''}">⬆ Level Up</button>
                </div>
            `;

            renderCharGrid();
        }

        function renderCharGrid() {
            let filtered = currentCharacters;

            // Role filter
            if (currentFilter !== 'all') {
                filtered = filtered.filter(char => (char.role || '').toLowerCase().includes(currentFilter));
            }

            // Text search — name, specialty, description, talent, materia
            if (charSearchTerm) {
                filtered = filtered.filter(char => {
                    const name    = (char.displayName || '').toLowerCase();
                    const spec    = (char.specialty   || '').toLowerCase();
                    const desc    = (char.description || '').toLowerCase();
                    const talent  = (char.talent      || '').toLowerCase();
                    const materia = (char.materia || []).map(m => m.name).join(' ').toLowerCase();
                    return name.includes(charSearchTerm) || spec.includes(charSearchTerm)
                        || desc.includes(charSearchTerm) || talent.includes(charSearchTerm)
                        || materia.includes(charSearchTerm);
                });
            }

            // Update result count badge without rebuilding controls
            const countEl = document.getElementById('charResultCount');
            if (countEl) {
                countEl.textContent = charSearchTerm ? `${filtered.length} result${filtered.length !== 1 ? 's' : ''}` : '';
            }

            const gridEl = document.getElementById('charGrid');
            if (!gridEl) return;
            let html = '';
            html += '';

            filtered.forEach(char => {
                const roleClass = char.role.toLowerCase().includes('dps') ? 'dps' : char.role.toLowerCase().includes('tank') ? 'tank' : char.role.toLowerCase().includes('healer') ? 'healer' : char.role.toLowerCase().includes('support') ? 'support' : '';
                const statusBadge = char.recruitedNotLeveled
                    ? `<span style="font-size:10px;background:rgba(0,255,204,0.1);color:#00ffcc;padding:2px 6px;border-radius:4px;margin-left:6px;">RECRUITED</span>`
                    : char.level === 0
                    ? `<span style="font-size:10px;background:rgba(255,255,255,0.08);color:#888;padding:2px 6px;border-radius:4px;margin-left:6px;">UNLEVELED</span>`
                    : char.level >= 500
                    ? `<span style="font-size:10px;background:rgba(255,215,0,0.15);color:#ffd700;padding:2px 6px;border-radius:4px;margin-left:6px;">⭐ MASTERED</span>`
                    : '';
                html += `
                    <div class="char-card" style="--char-img:url('portrait/${encodeURIComponent(char.displayName)}.png')">
                        <div class="char-portrait-wrap">
                            <div class="char-portrait" style="background-image:url('portrait/${encodeURIComponent(char.displayName)}.png')"></div>
                            <div class="lv-badge pixel-font">LV${char.level}</div>
                        </div>
                        <div class="char-info">
                            <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;">
                                <div style="display:flex;align-items:center;flex-wrap:wrap;gap:4px;">
                                    <div class="pixel-font char-name">${char.displayName}</div>
                                    ${statusBadge}
                                </div>
                                ${char.role ? `<span class="role-badge role-badge-${roleClass}">${char.role}</span>` : ''}
                            </div>
                            <div style="font-size:13px;color:#ccc;margin-top:8px;">Stats: ${char.stats || 'N/A'}</div>
                            ${materiaHtml(currentPlayer, char.materia, char.subVals || '', char.subTypes || '')}
                            <div class="awakening-pips">
                                ${awakeningPip(char.level, 100, char.awakening1)}
                                ${awakeningPip(char.level, 200, char.awakening2)}
                                ${awakeningPip(char.level, 500, char.awakening3)}
                            </div>
                            ${char.spe ? `<div style="font-size:13px;margin-top:10px;">Speed: ${char.spe}</div>` : ''}
                            ${char.specialty ? `<div style="font-size:13px;">Specialty: ${char.specialty}</div>` : ''}
                            ${char.description ? `<div style="font-size:12px;margin-top:8px;color:#ccc;">${char.description}</div>` : ''}
                            ${talentHtml(char.talent)}
                        </div>
                    </div>`;
            });
            gridEl.innerHTML = html;
        }

        function openModal(p) {
            const activeUnit = (p.unit || '').replace(/ /g, '').toLowerCase();
            const activeDisplayName = (p.unit || 'Unknown').split(' ').map(w => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase()).join(' ');

            const activeMateria = heroMateria(p, activeUnit);
            const activeLevel = parseInt(heroValue(p, 'awakeninglv', activeUnit)) || 0;

            // Character info from CSV
            const activeCharInfo = characterData[activeUnit] || characterData[(p.unit||'').toLowerCase()] || {};
            const activeRole = activeCharInfo.Role || p.role || '';
            const activeRoleClass = activeRole.toLowerCase().includes('dps') ? 'dps' : activeRole.toLowerCase().includes('tank') ? 'tank' : activeRole.toLowerCase().includes('healer') ? 'healer' : activeRole.toLowerCase().includes('support') ? 'support' : '';

            const activeMateriaHtml = materiaHtml(p, activeMateria, heroSubs(p, `sub${SEASON}`, activeUnit), heroSubs(p, `sub${SEASON}type`, activeUnit));

            document.getElementById('modalContent').innerHTML = `
                <span onclick="closeModal()" style="position:absolute;top:15px;right:25px;font-size:36px;cursor:pointer;color:#ff6666;">×</span>
                <h2>${p.username}</h2>
                <p style="font-size:13px;color:#aaa;margin-top:2px;margin-bottom:14px;">
                    ASC ${p.ascension || 0} &nbsp;·&nbsp;
                    <span style="color:#ffcc00;">AWAKENING ${p.awakeningexp || 0}%</span> &nbsp;·&nbsp;
                    Collection ${p.collection || 0}/${COLLECTION_TOTAL} &nbsp;·&nbsp;
                    Gil ${parseInt(p.gil||0).toLocaleString()} &nbsp;·&nbsp;
                    ${parseInt(p.wins||0).toLocaleString()} wins
                </p>

                <!-- Active Hero Card -->
                <div class="char-card" style="--char-img:url('portrait/${encodeURIComponent(activeDisplayName)}.png');margin-bottom:20px;border:2px solid #00ffcc;box-shadow:0 0 14px rgba(0,255,204,0.2);">
                    <div class="char-portrait-wrap">
                        <div class="char-portrait" style="background-image:url('portrait/${encodeURIComponent(activeDisplayName)}.png');width:80px;height:80px;"></div>
                        <div class="lv-badge pixel-font">LV${activeLevel}</div>
                    </div>
                    <div class="char-info">
                        <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;">
                            <div style="display:flex;align-items:center;gap:6px;">
                                <div class="pixel-font char-name">${activeDisplayName}</div>
                                <span class="active-tag pixel-font">ACTIVE</span>
                            </div>
                            ${activeRole ? `<span class="role-badge role-badge-${activeRoleClass}">${activeRole}</span>` : ''}
                        </div>
                        <div style="font-size:13px;color:#ccc;margin-top:6px;">Stats: ${activeCharInfo.Stats || 'N/A'}</div>
                        ${activeMateriaHtml}
                        <div class="awakening-pips" style="margin-top:12px;">
                            ${awakeningPip(activeLevel, 100, activeCharInfo.Awakening1 || '')}
                            ${awakeningPip(activeLevel, 200, activeCharInfo.Awakening2 || '')}
                            ${awakeningPip(activeLevel, 500, activeCharInfo.Awakening3 || '')}
                        </div>
                        ${activeCharInfo.Specialty ? `<div style="font-size:12px;color:#aaa;margin-top:8px;">Specialty: ${activeCharInfo.Specialty}</div>` : ''}
                        ${activeCharInfo.Description ? `<div style="font-size:12px;color:#ccc;margin-top:6px;line-height:1.5;">${activeCharInfo.Description}</div>` : ''}
                        ${talentHtml(heroTalent(activeCharInfo))}
                    </div>
                </div>

                <h2>Recruited Characters</h2>
                <div id="charControls"></div>
                <span id="charResultCount" style="font-size:12px;color:#aaa;display:block;margin:-10px 0 10px;"></span>
                <div id="charGrid" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:12px;"></div>
            `;
            document.getElementById('modal').style.display = 'block';
            renderCharacterGrid('all');
            console.log("Modal display set to block");
        }

        function levelUpScore(char, preferredRole) {
            const lv = char.level;
            const role = (char.role || '').toLowerCase();
            const pref = (preferredRole || '').toLowerCase();
            const roleBonus = (role && pref && role.includes(pref.split(' ')[0])) ? 0 : 1000;

            if (lv >= 500) return 90000 + roleBonus;                     // mastered — bottom
            if (lv === 0 && !char.recruitedNotLeveled) return 70000 + roleBonus; // ambiguous zero — near bottom
            if (char.recruitedNotLeveled) return 60000 + roleBonus;      // confirmed recruited, not started

            // Tier 1: approaching W100 — cheapest +2% Awakening, highest priority
            if (lv < 100) return 0 + (100 - lv) + roleBonus;

            // Tier 2: approaching W200 — still efficient, same Awakening gain as W100
            if (lv < 200) return 10000 + (200 - lv) + roleBonus;

            // Tier 3: approaching W500 — 300 wins for same +2%, lower ROI
            return 30000 + (500 - lv) + roleBonus;
        }

        function toggleSort(type) {
            if (!currentCharacters || !currentPlayer) return;
            window.currentSortMode = type;
            let sorted = [...(window.originalCharacters || currentCharacters)];
            if (type === 'level') {
                window.currentSortLevel = window.currentSortLevel === 'desc' ? 'asc' : 'desc';
                if (window.currentSortLevel === 'desc') {
                    sorted.sort((a, b) => b.level - a.level);
                } else {
                    sorted.sort((a, b) => a.level - b.level);
                }
            } else if (type === 'levelup') {
                sorted.sort((a, b) => levelUpScore(a, currentPlayer.role) - levelUpScore(b, currentPlayer.role));
            } else {
                window.currentSortAlpha = window.currentSortAlpha === 'asc' ? 'desc' : 'asc';
                if (window.currentSortAlpha === 'asc') {
                    sorted.sort((a, b) => a.name.localeCompare(b.name));
                } else {
                    sorted.sort((a, b) => b.name.localeCompare(a.name));
                }
            }
            currentCharacters = sorted;
            renderCharacterGrid(currentFilter);
        }

        function closeModal() {
            document.getElementById('modal').style.display = 'none';
        }

        function getMastered(p) {
            return Object.entries(p).filter(([k, v]) => {
                const cleanKey = k.toLowerCase().replace(/^["']+|["']+$/g, '');
                return cleanKey.startsWith('awakeninglv') && cleanKey !== 'awakeningexp'
                    && parseInt(String(v).replace(/["']/g, '') || 0) >= 500;
            }).length;
        }

        function buildSpriteRow(elementId, count) {
            const names = [...new Set(Object.values(characterData).map(c => c.Name || c.name).filter(Boolean))];
            const shuffled = names.sort(() => Math.random() - 0.5).slice(0, count);
            const html = shuffled.map(name => {
                const fileName = name.split(' ').map(w => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase()).join(' ');
                return `<img src="portrait/${encodeURIComponent(fileName)}.png" class="hero-sprite" alt="" title="${name}">`;
            }).join('');
            const el = document.getElementById(elementId);
            if (el) el.innerHTML = html;
        }

        buildSpriteRow('spriteRowLeft', 5);
        buildSpriteRow('spriteRowRight', 5);
        filterPlayers();
    </script>
</body>
</html>'''

    return html

# ====================== CONFIG ======================
ini_path = Path(r"C:\Users\User\Desktop\FFBOT\playerdatabase.ini")   # ←←← EDIT THIS LINE

output_path = Path("index.html")

if not ini_path.exists():
    print(f"❌ Could not find the .ini file at: {ini_path}")
else:
    players = parse_ffbot_ini(ini_path)
    players = assign_ranks(players)

    # Extract global NG+ level from metadata — gates which Materia are upgradeable
    _cfg = configparser.ConfigParser()
    _cfg.read(ini_path, encoding='utf-8')
    recordcycle = int(_cfg.get('metadata', 'recordcycle', fallback='1'))
    # Current season decides which Materia keys are live (sub6mat..., sub7mat...)
    season = int(_cfg.get('metadata', 'season', fallback='7'))
    # Channel-wide licenses, e.g. "Talent Cloud"
    licenses = parse_godot_array(_cfg.get('metadata', 'licenses', fallback='[]'))

    load_hired(ini_path.parent / "hire.ini", players)

    html_content = generate_html(players, recordcycle, season, licenses)
    output_path.write_text(html_content, encoding='utf-8')

    ranks_path = output_path.parent / "ranks.json"
    ranks_data = [
        {
            "username": p.get("username", ""),
            "rank": p.get("rank"),
            "awakeningPercent": int(float(p.get("awakeningexp", 0) or 0)),
            "unit": p.get("unit", ""),
            "role": p.get("role", ""),
            "ascension": int(p.get("ascension", 0) or 0),
        }
        for p in players
    ]
    ranks_path.write_text(json.dumps(ranks_data, ensure_ascii=False, indent=2), encoding='utf-8')

    print(f"SUCCESS! Generated roster with {len(players)} players")
    print(f"SUCCESS! index.html has been created in this folder")
    print(f"SUCCESS! ranks.json has been created in this folder")
    print("You can now upload index.html to GitHub Pages")
# ================================================