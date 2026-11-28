"""Controller integration for PS1 (DuckStation), PS2 (PCSX2), PS3 (RPCS3), RetroArch, PPSSPP, Dolphin, and Cemu."""
from pathlib import Path
import json, os, re, shutil, tempfile
from playhub_core import ROOT, atomic_json, read_json

SUPPORTED_SYSTEMS = ('PS1', 'PS2', 'PS3', 'Retro', 'PSP', 'GameCube-Wii', 'WiiU')

DEFAULT = {
    'Cross': 'A', 'Circle': 'B', 'Square': 'X', 'Triangle': 'Y',
    'Select': 'Back', 'Start': 'Start',
    'L1': 'LeftShoulder', 'R1': 'RightShoulder',
    'L2': 'LeftTrigger', 'R2': 'RightTrigger',
    'L3': 'LeftStick', 'R3': 'RightStick'
}
AXES = {
    'Up': 'DPadUp', 'Down': 'DPadDown', 'Left': 'DPadLeft', 'Right': 'DPadRight',
    'LLeft': '-LeftX', 'LRight': '+LeftX', 'LUp': '-LeftY', 'LDown': '+LeftY',
    'RLeft': '-RightX', 'RRight': '+RightX', 'RUp': '-RightY', 'RDown': '+RightY'
}
EXTRA_DEFAULTS = {**AXES, 'Pressure': 'None', 'Analog': 'None'}
ALL_DEFAULTS = {**DEFAULT, **EXTRA_DEFAULTS}

CHOICES = (
    'A', 'B', 'X', 'Y', 'Back', 'Start',
    'LeftShoulder', 'RightShoulder', 'LeftTrigger', 'RightTrigger',
    'LeftStick', 'RightStick',
    'DPadUp', 'DPadDown', 'DPadLeft', 'DPadRight',
    '-LeftX', '+LeftX', '-LeftY', '+LeftY',
    '-RightX', '+RightX', '-RightY', '+RightY',
    'None'
) + tuple('Button' + str(i) for i in range(128))

PS3 = {
    'A': 'South', 'B': 'East', 'X': 'West', 'Y': 'North',
    'Back': 'Back', 'Start': 'Start',
    'LeftShoulder': 'LB', 'RightShoulder': 'RB',
    'LeftTrigger': 'LT', 'RightTrigger': 'RT',
    'LeftStick': 'LS', 'RightStick': 'RS',
    'DPadUp': 'Up', 'DPadDown': 'Down', 'DPadLeft': 'Left', 'DPadRight': 'Right',
    '-LeftX': 'LS X-', '+LeftX': 'LS X+', '-LeftY': 'LS Y-', '+LeftY': 'LS Y+',
    '-RightX': 'RS X-', '+RightX': 'RS X+', '-RightY': 'RS Y-', '+RightY': 'RS Y+'
}
PS3_AXES = {
    'Left': 'Left', 'Right': 'Right', 'Up': 'Up', 'Down': 'Down',
    'Left Stick Left': 'LS X-', 'Left Stick Right': 'LS X+',
    'Left Stick Up': 'LS Y+', 'Left Stick Down': 'LS Y-',
    'Right Stick Left': 'RS X-', 'Right Stick Right': 'RS X+',
    'Right Stick Up': 'RS Y+', 'Right Stick Down': 'RS Y-'
}
PROFILE = ROOT / 'Data/gamepad-mapping.json'

FALLBACK_SDL_BASE = {
    'a': 'b0', 'b': 'b1', 'x': 'b2', 'y': 'b3',
    'leftshoulder': 'b4', 'rightshoulder': 'b5',
    'back': 'b6', 'start': 'b7',
    'leftstick': 'b8', 'rightstick': 'b9',
    'lefttrigger': 'a2', 'righttrigger': 'a5',
    'leftx': 'a0', 'lefty': 'a1', 'rightx': 'a2', 'righty': 'a3',
    'dpup': 'h0.1', 'dpright': 'h0.2', 'dpdown': 'h0.4', 'dpleft': 'h0.8'
}

def profile():
    data = read_json(PROFILE, {})
    saved_btns = data.get('buttons', {})
    mapping = dict(DEFAULT)
    if isinstance(saved_btns, dict):
        for k in DEFAULT:
            val = saved_btns.get(k)
            if val in CHOICES and val != 'None':
                mapping[k] = val
    saved_axes = data.get('axes', {})
    axes_map = dict(EXTRA_DEFAULTS)
    if isinstance(saved_axes, dict):
        for k in EXTRA_DEFAULTS:
            val = saved_axes.get(k)
            if val in CHOICES:
                axes_map[k] = val
    return {'buttons': mapping, 'axes': axes_map, 'auto': data.get('auto') is True}

def save_profile(buttons, auto=True, axes=None):
    clean_buttons = {}
    for k, default_val in DEFAULT.items():
        v = buttons.get(k, default_val)
        if v not in CHOICES or v == 'None':
            v = default_val
        clean_buttons[k] = v
    current_data = read_json(PROFILE, {})
    clean_axes = dict(EXTRA_DEFAULTS)
    source_axes = axes if isinstance(axes, dict) else current_data.get('axes', {})
    if isinstance(source_axes, dict):
        for k, default_val in EXTRA_DEFAULTS.items():
            v = source_axes.get(k, buttons.get(k, default_val))
            if v in CHOICES:
                clean_axes[k] = v
    else:
        for k, default_val in EXTRA_DEFAULTS.items():
            v = buttons.get(k, default_val)
            if v in CHOICES:
                clean_axes[k] = v
    atomic_json(PROFILE, {'buttons': clean_buttons, 'axes': clean_axes, 'auto': bool(auto)})

def ensure_pygame(app):
    if getattr(app, 'pg', None) is None:
        app.init_controller()
    if getattr(app, 'pg', None) is None:
        raise ValueError('Gamepad service is not active. Enable Gamepad in General and restart PlayHub.')
    if not app.pg.joystick.get_init():
        app.pg.joystick.init()
    return app.pg

def get_controller_mapping_and_name(app, index, joy):
    name = None
    base = None
    try:
        from pygame._sdl2 import controller
        if not controller.get_init():
            controller.init()
        if controller.is_controller(index):
            name = controller.name_forindex(index)
            ctrl = controller.Controller(index)
            base = ctrl.get_mapping()
    except Exception:
        pass
    if not isinstance(base, dict) or not base:
        base = dict(FALLBACK_SDL_BASE)
        try:
            if joy.get_numbuttons() >= 12 and joy.get_numaxes() >= 4:
                base.update({
                    'y': 'b0', 'b': 'b1', 'a': 'b2', 'x': 'b3',
                    'leftshoulder': 'b6', 'rightshoulder': 'b7',
                    'lefttrigger': 'b4', 'righttrigger': 'b5',
                    'back': 'b8', 'start': 'b9', 'leftstick': 'b10', 'rightstick': 'b11'
                })
        except Exception:
            pass
    if not name:
        try:
            name = joy.get_name()
        except Exception:
            name = 'Generic Gamepad'
    clean_name = re.sub(r'[,\r\n]+', ' ', str(name or 'Gamepad')).strip() or 'Gamepad'
    return base, clean_name

def devices(app):
    pg = ensure_pygame(app)
    found = []; counts = {}; selected = []
    for index in range(pg.joystick.get_count()):
        joy = pg.joystick.Joystick(index)
        base_map, name = get_controller_mapping_and_name(app, index, joy)
        counts[name] = counts.get(name, 0) + 1
        guid = ''
        try:
            guid = joy.get_guid()
        except Exception:
            pass
        found.append({
            'instance': joy.get_instance_id(),
            'sdl': len(found),
            'name': name,
            'guid': guid,
            'base_map': base_map,
            'rpcs3': name + ' ' + str(counts[name])
        })
    for instance, enabled in zip(app.controller_slots, app.controller_enabled):
        if enabled and instance is not None:
            match = next((x for x in found if x['instance'] == instance), None)
            if not match:
                raise ValueError('An enabled controller was disconnected. Reconnect it and retry.')
            selected.append(match)
    if not selected:
        raise ValueError('Enable at least one connected gamepad.')
    return selected

SDL_KEYS = {
    'A': 'a', 'B': 'b', 'X': 'x', 'Y': 'y', 'Back': 'back', 'Start': 'start',
    'LeftShoulder': 'leftshoulder', 'RightShoulder': 'rightshoulder',
    'LeftTrigger': 'lefttrigger', 'RightTrigger': 'righttrigger',
    'LeftStick': 'leftstick', 'RightStick': 'rightstick',
    'DPadUp': 'dpup', 'DPadDown': 'dpdown', 'DPadLeft': 'dpleft', 'DPadRight': 'dpright'
}
SDL_ALLOWED = set(SDL_KEYS.values()) | {
    'guide', 'dpup', 'dpdown', 'dpleft', 'dpright',
    'leftx', 'lefty', 'rightx', 'righty',
    'misc1', 'paddle1', 'paddle2', 'paddle3', 'paddle4', 'touchpad'
}

def make_sdl_override(guid, name, base_mapping, mapping):
    if not re.fullmatch(r'[0-9a-fA-F]{32}', str(guid)):
        raise ValueError('Invalid controller GUID.')
    name = re.sub(r'[,\r\n]+', ' ', str(name)).strip() or 'Gamepad'
    base = {}
    for key, value in base_mapping.items():
        if key in SDL_ALLOWED:
            value = str(value)
            if re.fullmatch(r'(?:[+-]?a[0-9]+~?|b[0-9]+|h[0-9]+\.[0-9]+)', value):
                base[key] = value
    for axis_key, default_axis in (('leftx', 'a0'), ('lefty', 'a1'), ('rightx', 'a2'), ('righty', 'a3')):
        base.setdefault(axis_key, default_axis)
    snapshot = dict(base)
    assigned_sources = {}
    for action in DEFAULT:
        value = mapping.get(action, DEFAULT[action])
        target_sdl_key = SDL_KEYS[DEFAULT[action]]
        if value.startswith('Button'):
            number = value[6:]
            if not number.isdigit() or int(number) > 127:
                raise ValueError('Invalid physical button mapping.')
            phys = 'b' + number
        else:
            sdl_lookup = SDL_KEYS.get(DEFAULT[action])
            phys = snapshot.get(sdl_lookup, base.get(sdl_lookup)) if sdl_lookup else None
        if phys:
            assigned_sources[phys] = action
            base[target_sdl_key] = phys
    dpad = {'dpup', 'dpdown', 'dpleft', 'dpright'}
    required = {SDL_KEYS[DEFAULT[a]] for a in DEFAULT} | dpad | {'leftx', 'lefty', 'rightx', 'righty'}
    for logical in list(base):
        if logical not in required and base[logical] in assigned_sources:
            del base[logical]
    parts = [guid, name] + [key + ':' + value for key, value in sorted(base.items())] + ['platform:Linux']
    return ','.join(parts) + ','

def sdl_override(app, mapping):
    pg = ensure_pygame(app)
    selected = devices(app)
    indexes = {}
    for i in range(pg.joystick.get_count()):
        joy = pg.joystick.Joystick(i)
        indexes[joy.get_instance_id()] = (i, joy)
    first_idx, first_joy = indexes[selected[0]['instance']]
    guid = first_joy.get_guid()
    base, name = get_controller_mapping_and_name(app, first_idx, first_joy)
    return make_sdl_override(guid, name, base, mapping)

def pad_values(index, mapping, kind, axes_mapping=None):
    prefix = 'SDL-' + str(index) + '/'
    out = {'Type': 'AnalogController' if kind == 'PS1' else 'DualShock2'}
    ax_source = axes_mapping if isinstance(axes_mapping, dict) else profile().get('axes', EXTRA_DEFAULTS)
    for key, default_val in AXES.items():
        val = ax_source.get(key, mapping.get(key, default_val))
        if not val or val == 'None':
            val = default_val
        if val.startswith('Button'):
            out[key] = prefix + val
        else:
            out[key] = prefix + ('+' if val.endswith('Trigger') else '') + val
    for key in DEFAULT:
        value = mapping.get(key, DEFAULT[key])
        logical = DEFAULT[key] if value.startswith('Button') else value
        out[key] = prefix + ('+' if logical.endswith('Trigger') else '') + logical
    if kind == 'PS2':
        pressure = ax_source.get('Pressure', mapping.get('Pressure', 'None'))
        if pressure and pressure != 'None':
            out['Pressure'] = prefix + (pressure if pressure.startswith('Button') else ('+' if pressure.endswith('Trigger') else '') + pressure)
    return out

def ini_edit(text, section, values):
    lines = text.splitlines(keepends=True); headers = []
    for i, line in enumerate(lines):
        m = re.match(r'^\s*\[([^]]+)\]\s*(?:[;#].*)?$', line.strip())
        if m: headers.append((i, m.group(1)))
    hits = [i for i, (pos, name) in enumerate(headers) if name == section]
    if len(hits) > 1:
        for dup_idx in reversed(hits[1:]):
            d_start = headers[dup_idx][0]
            d_end = headers[dup_idx + 1][0] if dup_idx + 1 < len(headers) else len(lines)
            del lines[d_start:d_end]
        return ini_edit(''.join(lines), section, values)
    if not hits:
        if lines and not lines[-1].endswith('\n'): lines[-1] += '\n'
        lines += ['\n[' + section + ']\n'] + [k + ' = ' + v + '\n' for k, v in values.items()]
        return ''.join(lines)
    h = hits[0]; start = headers[h][0]; end = headers[h + 1][0] if h + 1 < len(headers) else len(lines)
    missing = dict(values); content = []
    for line in lines[start + 1:end]:
        match = re.match(r'^\s*([^=;#]+?)\s*=.*$', line)
        key = match.group(1).strip() if match else None
        if key in values:
            if key in missing:
                content.append(key + ' = ' + values[key] + '\n'); missing.pop(key)
        else: content.append(line)
    if content and not content[-1].endswith('\n'): content[-1] += '\n'
    content.extend(k + ' = ' + v + '\n' for k, v in missing.items())
    return ''.join(lines[:start + 1] + content + lines[end:])

def make_rpcs3_player_block(player_num, device, mapping, axes_mapping=None):
    ax = axes_mapping if isinstance(axes_mapping, dict) else EXTRA_DEFAULTS
    def resolve_ps3(key, default_log):
        val = mapping.get(key, ax.get(key, default_log))
        if not val or val == 'None' or str(val).startswith('Button'):
            val = default_log
        return PS3.get(val, PS3.get(default_log, val))
    ls_up = 'LS Y+' if ax.get('LUp', '-LeftY') == '-LeftY' else resolve_ps3('LUp', '-LeftY')
    ls_down = 'LS Y-' if ax.get('LDown', '+LeftY') == '+LeftY' else resolve_ps3('LDown', '+LeftY')
    rs_up = 'RS Y+' if ax.get('RUp', '-RightY') == '-RightY' else resolve_ps3('RUp', '-RightY')
    rs_down = 'RS Y-' if ax.get('RDown', '+RightY') == '+RightY' else resolve_ps3('RDown', '+RightY')
    handler = 'SDL' if device else 'Null'
    dev_str = device if device else 'Null'
    lines = [
        f'Player {player_num} Input:\n',
        f'  Handler: {json.dumps(handler, ensure_ascii=False)}\n',
        f'  Device: {json.dumps(dev_str, ensure_ascii=False)}\n',
        '  Config:\n',
        f'    Left Stick Left: {json.dumps(resolve_ps3("LLeft", "-LeftX"))}\n',
        f'    Left Stick Down: {json.dumps(ls_down)}\n',
        f'    Left Stick Right: {json.dumps(resolve_ps3("LRight", "+LeftX"))}\n',
        f'    Left Stick Up: {json.dumps(ls_up)}\n',
        f'    Right Stick Left: {json.dumps(resolve_ps3("RLeft", "-RightX"))}\n',
        f'    Right Stick Down: {json.dumps(rs_down)}\n',
        f'    Right Stick Right: {json.dumps(resolve_ps3("RRight", "+RightX"))}\n',
        f'    Right Stick Up: {json.dumps(rs_up)}\n',
        f'    Start: {json.dumps(resolve_ps3("Start", "Start"))}\n',
        f'    Select: {json.dumps(resolve_ps3("Select", "Back"))}\n',
        '    PS Button: Guide\n',
        f'    Square: {json.dumps(resolve_ps3("Square", "X"))}\n',
        f'    Cross: {json.dumps(resolve_ps3("Cross", "A"))}\n',
        f'    Circle: {json.dumps(resolve_ps3("Circle", "B"))}\n',
        f'    Triangle: {json.dumps(resolve_ps3("Triangle", "Y"))}\n',
        f'    Left: {json.dumps(resolve_ps3("Left", "DPadLeft"))}\n',
        f'    Down: {json.dumps(resolve_ps3("Down", "DPadDown"))}\n',
        f'    Right: {json.dumps(resolve_ps3("Right", "DPadRight"))}\n',
        f'    Up: {json.dumps(resolve_ps3("Up", "DPadUp"))}\n',
        f'    R1: {json.dumps(resolve_ps3("R1", "RightShoulder"))}\n',
        f'    R2: {json.dumps(resolve_ps3("R2", "RightTrigger"))}\n',
        f'    R3: {json.dumps(resolve_ps3("R3", "RightStick"))}\n',
        f'    L1: {json.dumps(resolve_ps3("L1", "LeftShoulder"))}\n',
        f'    L2: {json.dumps(resolve_ps3("L2", "LeftTrigger"))}\n',
        f'    L3: {json.dumps(resolve_ps3("L3", "LeftStick"))}\n',
        '    Motion Sensor X:\n      Axis: ""\n      Mirrored: false\n      Shift: 0\n',
        '    Motion Sensor Y:\n      Axis: ""\n      Mirrored: false\n      Shift: 0\n',
        '    Motion Sensor Z:\n      Axis: ""\n      Mirrored: false\n      Shift: 0\n',
        '    Motion Sensor G:\n      Axis: ""\n      Mirrored: false\n      Shift: 0\n',
        '    Pressure Intensity Button: ""\n    Pressure Intensity Percent: 50\n',
        '    Pressure Intensity Toggle Mode: false\n    Pressure Intensity Deadzone: 0\n',
        '    Left Stick Multiplier: 100\n    Right Stick Multiplier: 100\n',
        '    Left Stick Deadzone: 8000\n    Right Stick Deadzone: 8000\n',
        '    Left Stick Anti-Deadzone: 0\n    Right Stick Anti-Deadzone: 0\n',
        '    Left Trigger Threshold: 0\n    Right Trigger Threshold: 0\n',
        '    Left Pad Squircling Factor: 8000\n    Right Pad Squircling Factor: 8000\n',
        '    Color Value R: 0\n    Color Value G: 0\n    Color Value B: 20\n',
        '    Led Low Battery Blink: true\n    Led Battery Indicator: false\n',
        '    Led Battery Indicator Brightness: 10\n    Led Special Effect: 0\n',
        '    Enable Large Vibration Motor: true\n    Enable Small Vibration Motor: true\n',
        '    Switch Vibration Motors: false\n    Mouse Movement Mode: Relative\n',
        '    Mouse Deadzone X Axis: 60\n    Mouse Deadzone Y Axis: 60\n',
        '    Mouse Acceleration X Axis: 200\n    Mouse Acceleration Y Axis: 250\n',
        '    Left Stick Lerp Factor: 100\n    Right Stick Lerp Factor: 100\n',
        '    Analog Button Lerp Factor: 100\n    Trigger Lerp Factor: 100\n',
        '    Device Class Type: 0\n    Vendor ID: 1356\n    Product ID: 616\n',
        '  Buddy Device: Null\n',
    ]
    return ''.join(lines)

def ps3_edit(text, selected, mapping, axes_mapping=None):
    lines = text.splitlines(keepends=True) if text.strip() else []
    sections = []
    for idx, line in enumerate(lines):
        stripped = line.rstrip('\r\n')
        if stripped and not stripped.lstrip().startswith('#') and not stripped.startswith(' '):
            m = re.match(r'^([^:#]+):\s*(?:[;#].*)?$', stripped)
            if m:
                sections.append((idx, m.group(1).strip()))
    out_blocks = {}
    section_order = []
    for idx_pos, (start_line, sec_name) in enumerate(sections):
        end_line = sections[idx_pos + 1][0] if idx_pos + 1 < len(sections) else len(lines)
        if sec_name not in out_blocks:
            section_order.append(sec_name)
        out_blocks[sec_name] = ''.join(lines[start_line:end_line])
    for player in range(1, 8):
        sec_name = f'Player {player} Input'
        device = selected[player - 1]['rpcs3'] if player <= 2 and len(selected) >= player else None
        if player in (1, 2) or sec_name not in out_blocks:
            out_blocks[sec_name] = make_rpcs3_player_block(player, device, mapping, axes_mapping)
            if sec_name not in section_order:
                section_order.append(sec_name)
    return ''.join(out_blocks[name] for name in section_order)

def retroarch_edit(text, selected, mapping, axes_mapping=None):
    bm = selected[0].get('base_map', FALLBACK_SDL_BASE) if selected else FALLBACK_SDL_BASE
    ax_map = axes_mapping if isinstance(axes_mapping, dict) else EXTRA_DEFAULTS

    def resolve_phys(logical_val, def_log):
        v = logical_val if (logical_val and logical_val != 'None') else def_log
        if str(v).startswith('Button') and str(v)[6:].isdigit():
            return ('btn', str(v)[6:])
        axis_direct = {
            '-LeftX': ('axis', '-0'), '+LeftX': ('axis', '+0'),
            '-LeftY': ('axis', '-1'), '+LeftY': ('axis', '+1'),
            '-RightX': ('axis', '-2'), '+RightX': ('axis', '+2'),
            '-RightY': ('axis', '-3'), '+RightY': ('axis', '+3'),
        }
        if v in axis_direct:
            return axis_direct[v]
        hat_direct = {
            'DPadUp': ('btn', 'h0up'), 'DPadDown': ('btn', 'h0down'),
            'DPadLeft': ('btn', 'h0left'), 'DPadRight': ('btn', 'h0right'),
        }
        sdl_k = SDL_KEYS.get(v, SDL_KEYS.get(def_log, ''))
        raw = str(bm.get(sdl_k, ''))
        if raw.startswith('b') and raw[1:].isdigit():
            return ('btn', raw[1:])
        if raw.startswith('h0.'):
            return hat_direct.get(v, ('btn', 'h0up'))
        if raw.lstrip('+-').startswith('a') and raw.lstrip('+-')[1:].rstrip('~').isdigit():
            return ('axis', '+' + raw.lstrip('+-')[1:].rstrip('~'))
        return hat_direct.get(v, ('btn', '0'))

    ra_targets = [
        ('b', 'Cross', 'A'),
        ('a', 'Circle', 'B'),
        ('y', 'Square', 'X'),
        ('x', 'Triangle', 'Y'),
        ('select', 'Select', 'Back'),
        ('start', 'Start', 'Start'),
        ('l', 'L1', 'LeftShoulder'),
        ('r', 'R1', 'RightShoulder'),
        ('l2', 'L2', 'LeftTrigger'),
        ('r2', 'R2', 'RightTrigger'),
        ('l3', 'L3', 'LeftStick'),
        ('r3', 'R3', 'RightStick'),
        ('up', 'Up', 'DPadUp'),
        ('down', 'Down', 'DPadDown'),
        ('left', 'Left', 'DPadLeft'),
        ('right', 'Right', 'DPadRight'),
    ]
    kv = {
        'input_joypad_driver': 'udev',
        'input_autodetect_enable': 'false',
        'config_save_on_exit': 'true',
        'input_quit_gamepad_combo': '4',
        'menu_swap_ok_cancel_buttons': 'false',
    }
    for player in (1, 2):
        p_prefix = f'input_player{player}_'
        sdl_idx = selected[player - 1]['sdl'] if len(selected) >= player else (player - 1)
        kv[p_prefix + 'joypad_index'] = str(sdl_idx)
        kv[p_prefix + 'l_x_minus_axis'] = '-0'
        kv[p_prefix + 'l_x_plus_axis'] = '+0'
        kv[p_prefix + 'l_y_minus_axis'] = '-1'
        kv[p_prefix + 'l_y_plus_axis'] = '+1'
        kv[p_prefix + 'r_x_minus_axis'] = '-2'
        kv[p_prefix + 'r_x_plus_axis'] = '+2'
        kv[p_prefix + 'r_y_minus_axis'] = '-3'
        kv[p_prefix + 'r_y_plus_axis'] = '+3'
        for ra_key, ps_key, def_log in ra_targets:
            chosen = mapping.get(ps_key, ax_map.get(ps_key, def_log))
            kind, code = resolve_phys(chosen, def_log)
            if kind == 'btn':
                kv[f'{p_prefix}{ra_key}_btn'] = code
                kv[f'{p_prefix}{ra_key}_axis'] = 'nul'
            else:
                kv[f'{p_prefix}{ra_key}_axis'] = code
                kv[f'{p_prefix}{ra_key}_btn'] = 'nul'

    lines = text.splitlines(keepends=True) if text.strip() else []
    remaining = dict(kv)
    out_lines = []
    for line in lines:
        m = re.match(r'^\s*([a-zA-Z0-9_]+)\s*=\s*.*$', line)
        if m and m.group(1) in kv:
            k = m.group(1)
            if k in remaining:
                out_lines.append(f'{k} = "{remaining.pop(k)}"\n')
        else:
            out_lines.append(line)
    if out_lines and not out_lines[-1].endswith('\n'):
        out_lines[-1] += '\n'
    for k, v in remaining.items():
        out_lines.append(f'{k} = "{v}"\n')

    try:
        append_cfg = ROOT / 'Data/retroarch-playhub-pad.cfg'
        append_cfg.parent.mkdir(parents=True, exist_ok=True)
        append_cfg.write_text(''.join(f'{k} = "{v}"\n' for k, v in kv.items()), encoding='utf-8')
    except OSError:
        pass
    return ''.join(out_lines)

def dolphin_edit(text, selected, mapping, axes_mapping=None):
    DOLPHIN_BTNS = {
        'A': '`Button S`', 'B': '`Button E`', 'X': '`Button W`', 'Y': '`Button N`',
        'Back': 'Back', 'Start': 'Start',
        'LeftShoulder': '`Shoulder L`', 'RightShoulder': '`Shoulder R`',
        'LeftTrigger': '`Trigger L`', 'RightTrigger': '`Trigger R`',
        'LeftStick': '`Thumb L`', 'RightStick': '`Thumb R`',
        'DPadUp': '`Pad N`', 'DPadDown': '`Pad S`', 'DPadLeft': '`Pad W`', 'DPadRight': '`Pad E`'
    }
    def resolve_dol(ps_key):
        val = mapping.get(ps_key, DEFAULT[ps_key])
        if str(val).startswith('Button') and str(val)[6:].isdigit():
            return f'`Button {val[6:]}`'
        return DOLPHIN_BTNS.get(val, DOLPHIN_BTNS[DEFAULT[ps_key]])
    for player in (1, 2):
        sec = f'GCPad{player}'
        if len(selected) >= player:
            dev = selected[player - 1]
            vals = {
                'Device': f'SDL/{dev["sdl"]}/{dev["name"]}',
                'Buttons/A': resolve_dol('Cross'),
                'Buttons/B': resolve_dol('Circle'),
                'Buttons/X': resolve_dol('Triangle'),
                'Buttons/Y': resolve_dol('Square'),
                'Buttons/Z': resolve_dol('R1'),
                'Buttons/Start': resolve_dol('Start'),
                'Triggers/L': resolve_dol('L2'),
                'Triggers/R': resolve_dol('R2'),
                'Main Stick/Up': '`Left Y+`',
                'Main Stick/Down': '`Left Y-`',
                'Main Stick/Left': '`Left X-`',
                'Main Stick/Right': '`Left X+`',
                'C-Stick/Up': '`Right Y+`',
                'C-Stick/Down': '`Right Y-`',
                'C-Stick/Left': '`Right X-`',
                'C-Stick/Right': '`Right X+`',
                'D-Pad/Up': '`Pad N`',
                'D-Pad/Down': '`Pad S`',
                'D-Pad/Left': '`Pad W`',
                'D-Pad/Right': '`Pad E`',
            }
        else:
            vals = {'Device': 'None'}
        text = ini_edit(text, sec, vals)
    return text

def ppsspp_edit(text, selected, mapping, axes_mapping=None):
    PPSSPP_CODES = {
        'A': '10-189', 'B': '10-190', 'X': '10-191', 'Y': '10-188',
        'LeftShoulder': '10-192', 'RightShoulder': '10-193',
        'LeftTrigger': '10-194', 'RightTrigger': '10-195',
        'Back': '10-196', 'Start': '10-197',
        'LeftStick': '10-106', 'RightStick': '10-107',
        'DPadUp': '10-19', 'DPadDown': '10-20', 'DPadLeft': '10-21', 'DPadRight': '10-22'
    }
    def code_for(ps_key, kb_fallback):
        val = mapping.get(ps_key, DEFAULT[ps_key])
        if str(val).startswith('Button') and str(val)[6:].isdigit():
            pad_code = f'10-{188 + int(val[6:])}'
        else:
            pad_code = PPSSPP_CODES.get(val, PPSSPP_CODES[DEFAULT[ps_key]])
        return f'{kb_fallback},{pad_code}'
    vals = {
        'Cross': code_for('Cross', '1-54'),
        'Circle': code_for('Circle', '1-52'),
        'Square': code_for('Square', '1-29'),
        'Triangle': code_for('Triangle', '1-47'),
        'Start': code_for('Start', '1-62'),
        'Select': code_for('Select', '1-66'),
        'L': code_for('L1', '1-45'),
        'R': code_for('R1', '1-51'),
        'Up': '1-19,10-19', 'Down': '1-20,10-20',
        'Left': '1-21,10-21', 'Right': '1-22,10-22',
        'An.Up': '1-37,10-4003', 'An.Down': '1-39,10-4002',
        'An.Left': '1-38,10-4001', 'An.Right': '1-40,10-4000',
    }
    return ini_edit(text, 'ControlMapping', vals)

def cemu_xml_generate(dev, mapping):
    CEMU_BTN_IDS = {
        'A': '0', 'B': '1', 'X': '2', 'Y': '3',
        'Back': '4', 'Start': '6',
        'LeftStick': '7', 'RightStick': '8',
        'LeftShoulder': '9', 'RightShoulder': '10',
        'DPadUp': '11', 'DPadDown': '12', 'DPadLeft': '13', 'DPadRight': '14',
        'LeftTrigger': '42', 'RightTrigger': '43'
    }
    def cid(ps_key):
        val = mapping.get(ps_key, DEFAULT[ps_key])
        if str(val).startswith('Button') and str(val)[6:].isdigit():
            return str(val)[6:]
        return CEMU_BTN_IDS.get(val, CEMU_BTN_IDS[DEFAULT[ps_key]])
    entries = [
        ('1', cid('Circle')), ('2', cid('Cross')), ('3', cid('Triangle')), ('4', cid('Square')),
        ('5', cid('L1')), ('6', cid('R1')), ('7', cid('L2')), ('8', cid('R2')),
        ('9', cid('Start')), ('10', cid('Select')),
        ('11', '11'), ('12', '12'), ('13', '13'), ('14', '14'),
        ('15', cid('L3')), ('16', cid('R3')),
        ('17', '38'), ('18', '44'), ('19', '39'), ('20', '45'),
        ('21', '40'), ('22', '46'), ('23', '41'), ('24', '47'),
    ]
    guid_str = dev.get('guid') or '030000005e0400008e02000010010000'
    map_lines = [f'      <entry>\n        <mapping>{m}</mapping>\n        <button>{b}</button>\n      </entry>' for m, b in entries]
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<emulated_controller>\n'
        '  <type>Wii U GamePad</type>\n'
        '  <controller>\n'
        '    <api>SDLController</api>\n'
        f'    <uuid>{dev["sdl"]}_{guid_str}</uuid>\n'
        f'    <display_name>{dev["name"]}</display_name>\n'
        '    <axis>\n      <deadzone>0.20</deadzone>\n      <range>1.00</range>\n    </axis>\n'
        '    <rotation>\n      <deadzone>0.20</deadzone>\n      <range>1.00</range>\n    </rotation>\n'
        '    <trigger>\n      <deadzone>0.20</deadzone>\n      <range>1.00</range>\n    </trigger>\n'
        '    <mappings>\n' + '\n'.join(map_lines) + '\n    </mappings>\n'
        '  </controller>\n'
        '</emulated_controller>\n'
    )

def select_best_path(candidates):
    existing = [p for p in candidates if p.is_file() and not p.is_symlink()]
    if existing:
        return existing
    for p in candidates:
        if '.var/app/' in p.as_posix():
            app_root = Path(str(p).split('.var/app/')[0]) / '.var/app' / str(p).split('.var/app/')[1].split('/')[0]
            if app_root.is_dir():
                return [p]
    return [candidates[0]]

def paths_multi(home):
    return {
        'PS1': select_best_path([
            home / '.local/share/duckstation/settings.ini',
            home / '.config/duckstation/settings.ini',
            home / '.var/app/org.duckstation.DuckStation/config/duckstation/settings.ini',
        ]),
        'PS2': select_best_path([
            home / '.config/PCSX2/inis/PCSX2.ini',
            home / '.var/app/net.pcsx2.PCSX2/config/PCSX2/inis/PCSX2.ini',
        ]),
        'PS3': select_best_path([
            home / '.config/rpcs3/input_configs/global/Default.yml',
            home / '.var/app/net.rpcs3.RPCS3/config/rpcs3/input_configs/global/Default.yml',
        ]),
        'Retro': [
            home / '.config/retroarch/retroarch.cfg',
            home / '.var/app/org.libretro.RetroArch/config/retroarch/retroarch.cfg',
            ROOT / 'Data/retroarch-playhub-pad.cfg',
        ],
        'PSP': select_best_path([
            home / '.config/ppsspp/PSP/SYSTEM/controls.ini',
            home / '.var/app/org.ppsspp.PPSSPP/config/ppsspp/PSP/SYSTEM/controls.ini',
        ]),
        'GameCube-Wii': select_best_path([
            home / '.config/dolphin-emu/GCPadNew.ini',
            home / '.var/app/org.DolphinEmu.dolphin-emu/config/dolphin-emu/GCPadNew.ini',
        ]),
        'WiiU': select_best_path([
            home / '.config/Cemu/controllerProfiles/controller0.xml',
            home / '.var/app/info.cemu.Cemu/config/Cemu/controllerProfiles/controller0.xml',
        ]),
    }

def paths(home):
    mp = paths_multi(home)
    return {k: v[0] for k, v in mp.items()}

def check_running():
    markers = ('duckstation', 'pcsx2', 'rpcs3', 'retroarch', 'ppsspp', 'dolphin', 'cemu')
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit(): continue
        try:
            if proc.stat().st_uid != os.geteuid() or int(proc.name) == os.getpid(): continue
            args = (proc / 'cmdline').read_bytes().split(b'\0')
            names = [os.path.basename(os.fsdecode(x)).lower() for x in args[:2] if x]
            if any(any(n == m or n.startswith(m + '-') or n.startswith(m + '.') for m in markers) for n in names):
                raise ValueError('Close any running emulator before applying controller mapping.')
        except (PermissionError, FileNotFoundError, ProcessLookupError): pass

def atomic(path, data, mode):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.playhub-pad-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f: f.write(data); f.flush(); os.fsync(f.fileno())
        os.chmod(name, mode); os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)

def apply(app, mapping, home=None, systems=SUPPORTED_SYSTEMS):
    selected = devices(app); check_running()
    all_targets = paths_multi(home or Path.home())
    if not systems or any(system not in all_targets for system in systems):
        raise ValueError('Invalid emulator selection.')
    axes_mapping = profile().get('axes', EXTRA_DEFAULTS)
    target_files = [(system, p) for system in systems for p in all_targets[system]]
    original = {}; updated = {}
    for system, path in target_files:
        if path.is_symlink():
            raise ValueError('Config path is a symlink: ' + str(path))
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_file():
            raw = path.read_bytes(); mode = path.stat().st_mode & 0o777; existed = True
        else:
            raw = b''; mode = 0o644; existed = False
        text = raw.decode('utf-8', errors='replace')
        original[(system, path)] = (raw, mode, existed)
        if system in ('PS1', 'PS2'):
            text = ini_edit(text, 'InputSources', {'SDL': 'true'})
            for player in (1, 2):
                values = pad_values(selected[player - 1]['sdl'], mapping, system, axes_mapping=axes_mapping) if len(selected) >= player else {'Type': 'None'}
                text = ini_edit(text, 'Pad' + str(player), values)
        elif system == 'PS3':
            text = ps3_edit(text, selected, mapping, axes_mapping=axes_mapping)
        elif system == 'Retro':
            text = retroarch_edit(text, selected, mapping, axes_mapping=axes_mapping)
        elif system == 'GameCube-Wii':
            text = dolphin_edit(text, selected, mapping, axes_mapping=axes_mapping)
        elif system == 'PSP':
            text = ppsspp_edit(text, selected, mapping, axes_mapping=axes_mapping)
        elif system == 'WiiU':
            text = cemu_xml_generate(selected[0], mapping)
        updated[(system, path)] = text.encode('utf-8')
    changed = [key for key in original if original[key][0] != updated[key] or not original[key][2]]
    if not changed:
        return selected, None
    base = ROOT / 'Data/backups'; base.mkdir(parents=True, exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix='before-gamepad-map-', dir=base))
    for idx, (system, path) in enumerate(original):
        if original[(system, path)][2]:
            shutil.copy2(path, backup / f'{system}-{idx}-{path.name}')
    written = []
    try:
        for key in changed:
            system, path = key
            atomic(path, updated[key], original[key][1]); written.append(key)
    except Exception:
        for key in reversed(written):
            system, path = key
            raw, mode, existed = original[key]
            if existed: atomic(path, raw, mode)
            else: path.unlink(missing_ok=True)
        raise
    return selected, backup
