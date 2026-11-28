"""Translate SDL's physical button/axis/hat bindings into PlayHub's logical names."""
SDL_NAMES = {
    'a': 'A', 'b': 'B', 'x': 'X', 'y': 'Y', 'back': 'Back', 'start': 'Start',
    'leftshoulder': 'LeftShoulder', 'rightshoulder': 'RightShoulder',
    'lefttrigger': 'LeftTrigger', 'righttrigger': 'RightTrigger',
    'leftstick': 'LeftStick', 'rightstick': 'RightStick',
    'dpup': 'DPadUp', 'dpdown': 'DPadDown', 'dpleft': 'DPadLeft', 'dpright': 'DPadRight'
}

PCSX2_LABELS = {
    'A': 'Cross', 'B': 'Circle', 'X': 'Square', 'Y': 'Triangle',
    'Back': 'Select', 'Start': 'Start',
    'LeftShoulder': 'L1', 'RightShoulder': 'R1',
    'LeftTrigger': 'L2', 'RightTrigger': 'R2',
    'LeftStick': 'Left Stick', 'RightStick': 'Right Stick',
    'DPadUp': 'D-Pad Up', 'DPadDown': 'D-Pad Down',
    'DPadLeft': 'D-Pad Left', 'DPadRight': 'D-Pad Right',
    '-LeftX': '-Left X', '+LeftX': '+Left X',
    '-LeftY': '-Left Y', '+LeftY': '+Left Y',
    '-RightX': '-Right X', '+RightX': '+Right X',
    '-RightY': '-Right Y', '+RightY': '+Right Y',
    'None': 'None'
}

def format_pcsx2_label(val, sdl_index=0):
    if not val or val == 'None':
        return 'None'
    prefix = f'SDL-{sdl_index} '
    if val.startswith('Button') and val[6:].isdigit():
        return f'{prefix}Button {val[6:]}'
    if val in PCSX2_LABELS:
        return prefix + PCSX2_LABELS[val]
    return prefix + str(val)

def resolve_button(mapping, button, preferred=None):
    if not isinstance(mapping, dict):
        return None
    wanted = 'b' + str(button)
    matches = [logical for key, logical in SDL_NAMES.items()
               if str(mapping.get(key, '')).lower() == wanted]
    if preferred in matches:
        return preferred
    return matches[0] if len(matches) == 1 else None

def resolve_axis(mapping, axis, direction, preferred=None, key_target=None):
    if not isinstance(mapping, dict):
        mapping = {}
    stick_map = {
        (0, -1): '-LeftX', (0, 1): '+LeftX',
        (1, -1): '-LeftY', (1, 1): '+LeftY',
        (2, -1): '-RightX', (2, 1): '+RightX',
        (3, -1): '-RightY', (3, 1): '+RightY',
    }
    for sdl_axis, neg_log, pos_log in (
        ('leftx', '-LeftX', '+LeftX'),
        ('lefty', '-LeftY', '+LeftY'),
        ('rightx', '-RightX', '+RightX'),
        ('righty', '-RightY', '+RightY'),
    ):
        bound = str(mapping.get(sdl_axis, '')).lower().rstrip('~')
        if bound == f'a{axis}':
            return pos_log if direction > 0 else neg_log

    wanted_variants = {f'a{axis}', f'+a{axis}', f'-a{axis}', f'a{axis}~', f'+a{axis}~'}
    matches = [logical for key, logical in SDL_NAMES.items()
               if str(mapping.get(key, '')).lower() in wanted_variants]
    if preferred in matches:
        return preferred
    if len(matches) == 1:
        return matches[0]
    if key_target in ('LUp', 'LDown', 'LLeft', 'LRight', 'RUp', 'RDown', 'RLeft', 'RRight'):
        return stick_map.get((axis, 1 if direction > 0 else -1))
    if direction > 0 and axis in (2, 4, 5):
        return 'LeftTrigger' if axis in (2, 4) else 'RightTrigger'
    return stick_map.get((axis, 1 if direction > 0 else -1))

def resolve_hat(hat_value):
    hx, hy = hat_value
    if hy > 0: return 'DPadUp'
    if hy < 0: return 'DPadDown'
    if hx < 0: return 'DPadLeft'
    if hx > 0: return 'DPadRight'
    return None
