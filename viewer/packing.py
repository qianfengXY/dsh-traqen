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
    if not isinstance(value, dict) or not any(key in value for key in ('format', 'strings', 'data')):
        return value
    if value.get('format') not in (FORMAT, COMPACT_FORMAT):
        raise ValueError('Unknown packed artifact format')
    if __package__:
        from .packed_artifact import validate
    else:
        from packed_artifact import validate
    validate(value)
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
    if (!value || !['format','strings','data'].some(key=>Object.hasOwn(value,key))) return value;
    const fail=()=>{throw new Error('Invalid packed artifact');};
    if (!['traqen-string-pool-v1','traqen-string-pool-v2'].includes(value.format) ||
        Object.keys(value).sort().join(',')!=='data,format,strings') fail();
    const pool = value.strings, radix = value.format === 'traqen-string-pool-v2' ? 36 : 10;
    if (!Array.isArray(pool) || pool.length>2000000) fail();
    let poolBytes=0, nodes=0, expanded=0;
    const encoder=new TextEncoder(), sizes=pool.map(text=>{
      if(typeof text!=='string') fail();
      const n=encoder.encode(text).length;poolBytes+=n;
      if(poolBytes>67108864) fail();return encoder.encode(JSON.stringify(text)).length-2;
    });
    // Python sorts Unicode code points, not JavaScript UTF-16 code units.
    const ordered=(a,b)=>{
      let i=0,j=0;
      while(i<a.length&&j<b.length){
        const x=a.codePointAt(i),y=b.codePointAt(j);if(x!==y)return x<y;
        i+=x>65535?2:1;j+=y>65535?2:1;
      }
      return i===a.length&&j<b.length;
    };
    for(let i=1;i<pool.length;i++) if(!ordered(pool[i-1],pool[i])) fail();
    const pattern=radix===36 ? /^(0|[1-9a-z][0-9a-z]*)$/ : /^(0|[1-9][0-9]*)$/;
    const ref=text=>{
      if(typeof text!=='string'||text.length>8||pattern.exec(text)?.[0]!==text) fail();
      const n=parseInt(text,radix);if(n>=pool.length) fail();return n;
    };
    const check=(item,depth)=>{
      if(++nodes>32000000 || depth>128) fail();expanded+=3;
      if(typeof item==='string') expanded+=sizes[ref(item)];
      else if(Array.isArray(item)) item.forEach(part=>check(part,depth+1));
      else if(item && typeof item==='object') Object.entries(item).forEach(([key,part])=>{
        expanded+=sizes[ref(key)]+4;check(part,depth+1);
      });
      else if(typeof item==='number') {
        if(!Number.isFinite(item)||(Number.isInteger(item)&&!Number.isSafeInteger(item))) fail();expanded+=24;
      }
      else if(item===null || typeof item==='boolean') expanded+=5;
      else fail();
      if(expanded>1073741824) fail();
    };
    check(value.data,0);
    const decode = item => typeof item === 'string' ? pool[ref(item)]
      : Array.isArray(item) ? item.map(decode)
      : item && typeof item === 'object' ? Object.fromEntries(Object.entries(item).map(([key, part]) => [pool[ref(key)], decode(part)]))
      : item;
    return decode(value.data);
  }
  // T15_PACKING_END
'''
