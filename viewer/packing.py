"""Lossless JSON string interning, not browser-side relationship derivation.

Every string (including object keys and source text) is stored once. String
references are decimal strings (v1), or shorter base36 strings (v2); numeric/boolean/null values stay
unchanged, so the decoder never guesses a value's type. Sorted pooling makes
identical input deterministic regardless of dictionary insertion order.
"""

FORMAT = 'traqen-string-pool-v1'
COMPACT_FORMAT = 'traqen-string-pool-v2'


def _base36(number):
    digits = '0123456789abcdefghijklmnopqrstuvwxyz'
    result = ''
    while number:
        number, remainder = divmod(number, 36)
        result = digits[remainder] + result
    return result or '0'


def pack(payload, *, compact=False):
    strings = set()

    def collect(value):
        if isinstance(value, str):
            strings.add(value)
        elif isinstance(value, dict):
            for key, item in value.items():
                if not isinstance(key, str):
                    raise ValueError('String-pool JSON keys must be strings')
                strings.add(key)
                collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)

    collect(payload)
    pool = sorted(strings)
    ids = {value: (_base36(i) if compact else str(i)) for i, value in enumerate(pool)}

    def encode(value):
        if isinstance(value, str):
            return ids[value]
        if isinstance(value, dict):
            return {ids[key]: encode(item) for key, item in value.items()}
        if isinstance(value, list):
            return [encode(item) for item in value]
        return value

    return {'format': COMPACT_FORMAT if compact else FORMAT, 'strings': pool, 'data': encode(payload)}


def unpack(value):
    """Independent Python inverse for artifact and equivalence tests."""
    if not isinstance(value, dict) or value.get('format') not in (FORMAT, COMPACT_FORMAT):
        return value
    pool = value['strings']
    radix = 36 if value['format'] == COMPACT_FORMAT else 10

    def decode(item):
        if isinstance(item, str):
            return pool[int(item, radix)]
        if isinstance(item, list):
            return [decode(part) for part in item]
        if isinstance(item, dict):
            return {pool[int(key, radix)]: decode(part) for key, part in item.items()}
        return item

    return decode(value['data'])


UNPACK_JS = r'''  // T15_PACKING_START: lossless data decoding only, never graph traversal.
  function unpackPayload(value) {
    if (!value || !['traqen-string-pool-v1','traqen-string-pool-v2'].includes(value.format)) return value;
    const pool = value.strings, radix = value.format === 'traqen-string-pool-v2' ? 36 : 10;
    const decode = item => typeof item === 'string' ? pool[parseInt(item,radix)]
      : Array.isArray(item) ? item.map(decode)
      : item && typeof item === 'object' ? Object.fromEntries(Object.entries(item).map(([key, part]) => [pool[parseInt(key,radix)], decode(part)]))
      : item;
    return decode(value.data);
  }
  // T15_PACKING_END
'''
