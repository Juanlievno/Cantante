"""Input channel selection shared by monitoring, SHOW and streaming."""
def selected_channels(value, count):
    value = str(getattr(value, 'value', value))
    if value.startswith('channels:'):
        channels = [int(x) for x in value[9:].split(',')]
    elif value == 'right':
        channels = [1]
    elif value in ('mono','left'):
        channels = [0]
    else:
        channels = list(range(count))
    if not channels or len(set(channels)) != len(channels) or any(c < 0 or c >= count for c in channels):
        raise ValueError('Los canales elegidos no están disponibles en esta entrada.')
    return channels

def channel_options(count):
    result = [('Todos los canales · mezcla', 'mix')]
    result += [(f'Canal {i+1} · mono',f'channels:{i}') for i in range(count)]
    result += [(f'Canales {i+1} + {i+2}',f'channels:{i},{i+1}') for i in range(count-1)]
    return result if count else []
