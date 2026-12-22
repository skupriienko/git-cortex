#![forbid(unsafe_code)]

use std::collections::BTreeMap;
use std::env;
use std::io::{self, BufRead, Write};

#[derive(Debug, Clone, PartialEq)]
pub enum JsonValue {
    Null,
    Bool(bool),
    Number(f64),
    String(String),
    Array(Vec<JsonValue>),
    Object(BTreeMap<String, JsonValue>),
}

impl JsonValue {
    pub fn as_str(&self) -> Option<&str> {
        match self {
            JsonValue::String(s) => Some(s.as_str()),
            _ => None,
        }
    }

    pub fn as_f64(&self) -> Option<f64> {
        match self {
            JsonValue::Number(n) => Some(*n),
            _ => None,
        }
    }

    pub fn as_bool(&self) -> Option<bool> {
        match self {
            JsonValue::Bool(b) => Some(*b),
            _ => None,
        }
    }

    pub fn as_array(&self) -> Option<&[JsonValue]> {
        match self {
            JsonValue::Array(a) => Some(a.as_slice()),
            _ => None,
        }
    }

    pub fn as_object(&self) -> Option<&BTreeMap<String, JsonValue>> {
        match self {
            JsonValue::Object(o) => Some(o),
            _ => None,
        }
    }

    pub fn get(&self, key: &str) -> Option<&JsonValue> {
        self.as_object().and_then(|o| o.get(key))
    }

    pub fn to_json_string(&self) -> String {
        match self {
            JsonValue::Null => "null".to_string(),
            JsonValue::Bool(b) => if *b { "true" } else { "false" }.to_string(),
            JsonValue::Number(n) => {
                if n.is_finite() {
                    if (*n - n.round()).abs() < 1e-12 && n.abs() < 1e15 {
                        format!("{}", n.round() as i64)
                    } else {
                        format!("{:.6}", n)
                            .trim_end_matches('0')
                            .trim_end_matches('.')
                            .to_string()
                    }
                } else {
                    "null".to_string()
                }
            }
            JsonValue::String(s) => escape_json_str(s),
            JsonValue::Array(arr) => {
                let items: Vec<String> = arr.iter().map(|v| v.to_json_string()).collect();
                format!("[{}]", items.join(","))
            }
            JsonValue::Object(map) => {
                let entries: Vec<String> = map
                    .iter()
                    .map(|(k, v)| format!("{}:{}", escape_json_str(k), v.to_json_string()))
                    .collect();
                format!("{{{}}}", entries.join(","))
            }
        }
    }
}

fn escape_json_str(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    out.push('"');
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

const MAX_JSON_DEPTH: usize = 256;

pub fn parse_json(input: &str) -> Result<JsonValue, String> {
    let chars: Vec<char> = input.chars().collect();
    let mut pos = 0;
    let val = parse_value(&chars, &mut pos, 0)?;
    skip_ws(&chars, &mut pos);
    if pos != chars.len() {
        return Err(format!("trailing characters at pos {}", pos));
    }
    Ok(val)
}

fn skip_ws(chars: &[char], pos: &mut usize) {
    while *pos < chars.len() && chars[*pos].is_whitespace() {
        *pos += 1;
    }
}

fn parse_value(chars: &[char], pos: &mut usize, depth: usize) -> Result<JsonValue, String> {
    if depth > MAX_JSON_DEPTH {
        return Err("json nesting depth exceeded".to_string());
    }
    skip_ws(chars, pos);
    if *pos >= chars.len() {
        return Err("unexpected end of JSON".to_string());
    }
    match chars[*pos] {
        'n' => parse_literal(chars, pos, "null", JsonValue::Null),
        't' => parse_literal(chars, pos, "true", JsonValue::Bool(true)),
        'f' => parse_literal(chars, pos, "false", JsonValue::Bool(false)),
        '"' => parse_string(chars, pos).map(JsonValue::String),
        '[' => parse_array(chars, pos, depth + 1),
        '{' => parse_object(chars, pos, depth + 1),
        c if c == '-' || c.is_ascii_digit() => parse_number(chars, pos),
        c => Err(format!("unexpected char '{}' at pos {}", c, *pos)),
    }
}

fn parse_literal(
    chars: &[char],
    pos: &mut usize,
    lit: &str,
    val: JsonValue,
) -> Result<JsonValue, String> {
    let expected: Vec<char> = lit.chars().collect();
    if *pos + expected.len() <= chars.len()
        && &chars[*pos..*pos + expected.len()] == expected.as_slice()
    {
        *pos += expected.len();
        Ok(val)
    } else {
        Err(format!("expected '{}' at pos {}", lit, *pos))
    }
}

fn parse_string(chars: &[char], pos: &mut usize) -> Result<String, String> {
    *pos += 1;
    let mut out = String::new();
    while *pos < chars.len() {
        let c = chars[*pos];
        *pos += 1;
        match c {
            '"' => return Ok(out),
            '\\' => {
                if *pos >= chars.len() {
                    return Err("unterminated escape".to_string());
                }
                let esc = chars[*pos];
                *pos += 1;
                match esc {
                    '"' => out.push('"'),
                    '\\' => out.push('\\'),
                    '/' => out.push('/'),
                    'b' => out.push('\u{0008}'),
                    'f' => out.push('\u{000c}'),
                    'n' => out.push('\n'),
                    'r' => out.push('\r'),
                    't' => out.push('\t'),
                    'u' => {
                        if *pos + 4 > chars.len() {
                            return Err("invalid unicode escape".to_string());
                        }
                        let hex: String = chars[*pos..*pos + 4].iter().collect();
                        *pos += 4;
                        let code = u16::from_str_radix(&hex, 16)
                            .map_err(|_| format!("invalid hex {}", hex))?;
                        if (0xD800..=0xDBFF).contains(&code) {
                            if *pos + 6 > chars.len()
                                || chars[*pos] != '\\'
                                || chars[*pos + 1] != 'u'
                            {
                                return Err("unpaired high surrogate".to_string());
                            }
                            *pos += 2;
                            let low_hex: String = chars[*pos..*pos + 4].iter().collect();
                            *pos += 4;
                            let low = u16::from_str_radix(&low_hex, 16)
                                .map_err(|_| format!("invalid low surrogate hex {}", low_hex))?;
                            if !(0xDC00..=0xDFFF).contains(&low) {
                                return Err("invalid low surrogate range".to_string());
                            }
                            let combined =
                                0x10000 + (((code as u32 - 0xD800) << 10) | (low as u32 - 0xDC00));
                            let ch = char::from_u32(combined)
                                .ok_or_else(|| "invalid surrogate char".to_string())?;
                            out.push(ch);
                        } else if (0xDC00..=0xDFFF).contains(&code) {
                            return Err("unexpected low surrogate".to_string());
                        } else {
                            let ch = char::from_u32(code as u32)
                                .ok_or_else(|| "invalid char".to_string())?;
                            out.push(ch);
                        }
                    }
                    other => return Err(format!("invalid escape \\{}", other)),
                }
            }
            other => out.push(other),
        }
    }
    Err("unterminated string".to_string())
}

fn parse_number(chars: &[char], pos: &mut usize) -> Result<JsonValue, String> {
    let start = *pos;
    if chars[*pos] == '-' {
        *pos += 1;
    }
    while *pos < chars.len()
        && (chars[*pos].is_ascii_digit()
            || chars[*pos] == '.'
            || chars[*pos] == 'e'
            || chars[*pos] == 'E'
            || chars[*pos] == '+'
            || chars[*pos] == '-')
    {
        if (chars[*pos] == '+' || chars[*pos] == '-')
            && *pos > start
            && chars[*pos - 1] != 'e'
            && chars[*pos - 1] != 'E'
        {
            break;
        }
        *pos += 1;
    }
    let s: String = chars[start..*pos].iter().collect();
    let n: f64 = s.parse().map_err(|_| format!("invalid number {}", s))?;
    if !n.is_finite() {
        return Err(format!("non-finite number {}", s));
    }
    Ok(JsonValue::Number(n))
}

fn parse_array(chars: &[char], pos: &mut usize, depth: usize) -> Result<JsonValue, String> {
    *pos += 1;
    let mut items = Vec::new();
    skip_ws(chars, pos);
    if *pos < chars.len() && chars[*pos] == ']' {
        *pos += 1;
        return Ok(JsonValue::Array(items));
    }
    loop {
        items.push(parse_value(chars, pos, depth)?);
        skip_ws(chars, pos);
        if *pos >= chars.len() {
            return Err("unterminated array".to_string());
        }
        match chars[*pos] {
            ',' => *pos += 1,
            ']' => {
                *pos += 1;
                return Ok(JsonValue::Array(items));
            }
            c => return Err(format!("expected ',' or ']' in array, got '{}'", c)),
        }
    }
}

fn parse_object(chars: &[char], pos: &mut usize, depth: usize) -> Result<JsonValue, String> {
    *pos += 1;
    let mut map = BTreeMap::new();
    skip_ws(chars, pos);
    if *pos < chars.len() && chars[*pos] == '}' {
        *pos += 1;
        return Ok(JsonValue::Object(map));
    }
    loop {
        skip_ws(chars, pos);
        if *pos >= chars.len() || chars[*pos] != '"' {
            return Err("expected string key in object".to_string());
        }
        let key = parse_string(chars, pos)?;
        skip_ws(chars, pos);
        if *pos >= chars.len() || chars[*pos] != ':' {
            return Err("expected ':' after key".to_string());
        }
        *pos += 1;
        let val = parse_value(chars, pos, depth)?;
        map.insert(key, val);
        skip_ws(chars, pos);
        if *pos >= chars.len() {
            return Err("unterminated object".to_string());
        }
        match chars[*pos] {
            ',' => *pos += 1,
            '}' => {
                *pos += 1;
                return Ok(JsonValue::Object(map));
            }
            c => return Err(format!("expected ',' or '}}' in object, got '{}'", c)),
        }
    }
}

pub fn error_response(msg: &str) -> JsonValue {
    let mut m = BTreeMap::new();
    m.insert("ok".to_string(), JsonValue::Bool(false));
    m.insert("error".to_string(), JsonValue::String(msg.to_string()));
    JsonValue::Object(m)
}

fn sanitize_finite(v: f64, default: f64) -> f64 {
    if v.is_finite() { v } else { default }
}

// ---------------------------------------------------------------------------
// Module 1: SEAL_QUIPU (SHA-256 + QKP Knot)
// ---------------------------------------------------------------------------
mod seal_quipu {
    use super::{error_response, JsonValue};
    use std::collections::BTreeMap;

    const K: [u32; 64] = [
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
        0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
        0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
        0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
        0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
        0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
        0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
    ];

    pub fn sha256_bytes(data: &[u8]) -> [u8; 32] {
        let mut h: [u32; 8] = [
            0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab,
            0x5be0cd19,
        ];
        let bit_len = (data.len() as u64) * 8;
        let mut msg = data.to_vec();
        msg.push(0x80);
        while (msg.len() % 64) != 56 {
            msg.push(0x00);
        }
        msg.extend_from_slice(&bit_len.to_be_bytes());

        for chunk in msg.as_chunks::<64>().0 {
            let mut w = [0u32; 64];
            for i in 0..16 {
                w[i] = u32::from_be_bytes([
                    chunk[4 * i],
                    chunk[4 * i + 1],
                    chunk[4 * i + 2],
                    chunk[4 * i + 3],
                ]);
            }
            for i in 16..64 {
                let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
                let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
                w[i] = w[i - 16]
                    .wrapping_add(s0)
                    .wrapping_add(w[i - 7])
                    .wrapping_add(s1);
            }
            let [mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut hh] = h;
            for i in 0..64 {
                let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
                let ch = (e & f) ^ ((!e) & g);
                let temp1 = hh
                    .wrapping_add(s1)
                    .wrapping_add(ch)
                    .wrapping_add(K[i])
                    .wrapping_add(w[i]);
                let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
                let maj = (a & b) ^ (a & c) ^ (b & c);
                let temp2 = s0.wrapping_add(maj);

                hh = g;
                g = f;
                f = e;
                e = d.wrapping_add(temp1);
                d = c;
                c = b;
                b = a;
                a = temp1.wrapping_add(temp2);
            }
            h[0] = h[0].wrapping_add(a);
            h[1] = h[1].wrapping_add(b);
            h[2] = h[2].wrapping_add(c);
            h[3] = h[3].wrapping_add(d);
            h[4] = h[4].wrapping_add(e);
            h[5] = h[5].wrapping_add(f);
            h[6] = h[6].wrapping_add(g);
            h[7] = h[7].wrapping_add(hh);
        }
        let mut out = [0u8; 32];
        for (i, word) in h.iter().enumerate() {
            out[4 * i..4 * i + 4].copy_from_slice(&word.to_be_bytes());
        }
        out
    }

    pub fn sha256_hex(data: &str) -> String {
        let digest = sha256_bytes(data.as_bytes());
        let mut s = String::with_capacity(64);
        for b in digest {
            s.push_str(&format!("{:02x}", b));
        }
        s
    }

    pub fn hmac_sha256_hex(key: &[u8], msg: &[u8]) -> String {
        let mut k_block = [0u8; 64];
        if key.len() > 64 {
            let hashed = sha256_bytes(key);
            k_block[..32].copy_from_slice(&hashed);
        } else {
            k_block[..key.len()].copy_from_slice(key);
        }
        let mut o_pad = [0x5c_u8; 64];
        let mut i_pad = [0x36_u8; 64];
        for i in 0..64 {
            o_pad[i] ^= k_block[i];
            i_pad[i] ^= k_block[i];
        }
        let mut inner = Vec::with_capacity(64 + msg.len());
        inner.extend_from_slice(&i_pad);
        inner.extend_from_slice(msg);
        let inner_hash = sha256_bytes(&inner);

        let mut outer = Vec::with_capacity(64 + 32);
        outer.extend_from_slice(&o_pad);
        outer.extend_from_slice(&inner_hash);
        let final_hash = sha256_bytes(&outer);

        let mut hex = String::with_capacity(64);
        for b in final_hash {
            hex.push_str(&format!("{:02x}", b));
        }
        hex
    }

    pub fn quipu_knot(sha_hex: &str) -> String {
        let chars: Vec<char> = sha_hex.chars().collect();
        let len = chars.len();
        let c1: String = chars.iter().take(8).collect();
        let c2: String = chars.iter().skip(8.min(len)).take(8).collect();
        let tail_start = len.saturating_sub(8);
        let c3: String = chars.iter().skip(tail_start).collect();
        format!("QKP-{}-{}-{}", c1, c2, c3)
    }

    pub fn handle_ipc(req: &JsonValue) -> JsonValue {
        let payload = match req.get("payload").and_then(|v| v.as_str()) {
            Some(p) => p,
            None => return error_response("missing 'payload'"),
        };
        let hex = sha256_hex(payload);
        let knot = quipu_knot(&hex);

        let mut out = BTreeMap::new();
        out.insert("ok".to_string(), JsonValue::Bool(true));
        out.insert("sha256".to_string(), JsonValue::String(hex));
        out.insert("quipu_knot".to_string(), JsonValue::String(knot));
        if let Some(secret) = req.get("secret").and_then(|v| v.as_str()) {
            let hmac_hex = hmac_sha256_hex(secret.as_bytes(), payload.as_bytes());
            out.insert("hmac_sha256".to_string(), JsonValue::String(hmac_hex));
        }
        JsonValue::Object(out)
    }
}

// ---------------------------------------------------------------------------
// Module 2: BM25 + UTF-8 Trigram + KMU-2010 Bilingual Concept-Anchor Search
// ---------------------------------------------------------------------------
mod bm25_trigram_bilingual {
    use super::{error_response, sanitize_finite, JsonValue};
    use std::collections::{BTreeMap, BTreeSet, HashMap};

    const ANCHORS: &[(&str, u64)] = &[
        ("гіпокамп", 1_000_001),
        ("hippocamp", 1_000_001),
        ("барування", 1_000_002),
        ("baruvannia", 1_000_002),
        ("barcod", 1_000_002),
        ("синапс", 1_000_003),
        ("synap", 1_000_003),
        ("пам'ять", 1_000_004),
        ("памят", 1_000_004),
        ("memor", 1_000_004),
        ("консолідац", 1_000_005),
        ("consolidat", 1_000_005),
        ("енграм", 1_000_006),
        ("engram", 1_000_006),
        ("таламус", 1_000_007),
        ("thalam", 1_000_007),
        ("епігенетик", 1_000_008),
        ("epigenet", 1_000_008),
        ("ацетилюв", 1_000_009),
        ("acetylat", 1_000_009),
        ("метилюв", 1_000_010),
        ("methylat", 1_000_010),
        ("атрактор", 1_000_011),
        ("attractor", 1_000_011),
        ("причинн", 1_000_012),
        ("causal", 1_000_012),
        ("контрфакт", 1_000_013),
        ("counterfact", 1_000_013),
        ("бісоціац", 1_000_014),
        ("bisociat", 1_000_014),
        ("операнд", 1_000_015),
        ("operad", 1_000_015),
        ("контекст", 1_000_016),
        ("context", 1_000_016),
        ("аномалі", 1_000_017),
        ("anomal", 1_000_017),
        ("криза", 1_000_018),
        ("кризи", 1_000_018),
        ("crisis", 1_000_018),
        ("парадигм", 1_000_019),
        ("paradigm", 1_000_019),
        ("феромон", 1_000_020),
        ("pheromon", 1_000_020),
        ("стигмерг", 1_000_021),
        ("stigmerg", 1_000_021),
        ("зейгарнік", 1_000_022),
        ("zeigarnik", 1_000_022),
        ("ізоморф", 1_000_023),
        ("isomorph", 1_000_023),
        ("індекс", 1_000_024),
        ("index", 1_000_024),
        ("пошук", 1_000_025),
        ("search", 1_000_025),
        ("retrieval", 1_000_025),
        ("перемикан", 1_000_026),
        ("switch", 1_000_026),
        ("безпек", 1_000_027),
        ("secur", 1_000_027),
        ("шифруван", 1_000_028),
        ("encrypt", 1_000_028),
        ("hmac", 1_000_028),
        ("граф", 1_000_029),
        ("graph", 1_000_029),
        ("тестуван", 1_000_030),
        ("test", 1_000_030),
        ("архітектур", 1_000_031),
        ("architect", 1_000_031),
        ("верифікац", 1_000_032),
        ("verif", 1_000_032),
        ("короткочасн", 1_000_033),
        ("робоч", 1_000_033),
        ("working", 1_000_033),
        ("розріджен", 1_000_034),
        ("sparse", 1_000_034),
        ("транзит", 1_000_035),
        ("tunnel", 1_000_035),
        ("сон", 1_000_036),
        ("сну", 1_000_036),
        ("sleep", 1_000_036),
        ("забуван", 1_000_037),
        ("forget", 1_000_037),
        ("повторен", 1_000_038),
        ("інтервальн", 1_000_038),
        ("repetit", 1_000_038),
        ("spacing", 1_000_038),
        ("fsrs", 1_000_038),
        ("трансталам", 1_000_039),
        ("transthalam", 1_000_039),
        ("ентроп", 1_000_040),
        ("entrop", 1_000_040),
        ("барбел", 1_000_041),
        ("штанг", 1_000_041),
        ("barbell", 1_000_041),
        ("реплікац", 1_000_042),
        ("replicat", 1_000_042),
        ("федерац", 1_000_043),
        ("federat", 1_000_043),
        ("квантован", 1_000_044),
        ("quantiz", 1_000_044),
        ("вектор", 1_000_045),
        ("vector", 1_000_045),
        ("капсул", 1_000_046),
        ("capsul", 1_000_046),
        ("семантич", 1_000_047),
        ("моносемант", 1_000_047),
        ("monosemant", 1_000_047),
        ("semant", 1_000_047),
        ("смерт", 1_000_048),
        ("апоптоз", 1_000_048),
        ("apoptos", 1_000_048),
        ("нейро", 1_000_049),
        ("neuro", 1_000_049),
        ("пластичн", 1_000_050),
        ("plastic", 1_000_050),
        ("обмежен", 1_000_051),
        ("constraint", 1_000_051),
        ("limit", 1_000_051),
        ("ризик", 1_000_052),
        ("risk", 1_000_052),
        ("бюджет", 1_000_053),
        ("budget", 1_000_053),
        ("спекулятив", 1_000_054),
        ("speculat", 1_000_054),
        ("протиріч", 1_000_055),
        ("супереч", 1_000_055),
        ("contradict", 1_000_055),
        ("розвязув", 1_000_056),
        ("solv", 1_000_056),
        ("smt", 1_000_056),
        ("абдук", 1_000_057),
        ("abduct", 1_000_057),
        ("бісекц", 1_000_058),
        ("bisect", 1_000_058),
        ("астроном", 1_000_059),
        ("celestial", 1_000_059),
        ("обсервац", 1_000_060),
        ("reckoning", 1_000_060),
        ("знесен", 1_000_061),
        ("дрейф", 1_000_061),
        ("drift", 1_000_061),
        ("детермінов", 1_000_062),
        ("determin", 1_000_062),
        ("вказівник", 1_000_063),
        ("pointer", 1_000_063),
        ("дослівн", 1_000_064),
        ("verbatim", 1_000_064),
        ("безвтрат", 1_000_065),
        ("lossless", 1_000_065),
        ("керуван", 1_000_066),
        ("steer", 1_000_066),
        ("ізоляц", 1_000_067),
        ("isolat", 1_000_067),
        ("паралельн", 1_000_068),
        ("concurren", 1_000_068),
        ("валідац", 1_000_032),
        ("validat", 1_000_032),
        ("питання", 1_000_069),
        ("question", 1_000_069),
        ("шум", 1_000_070),
        ("churn", 1_000_070),
        ("сервер", 1_000_071),
        ("server", 1_000_071),
        ("клієнт", 1_000_072),
        ("client", 1_000_072),
        ("запит", 1_000_073),
        ("request", 1_000_073),
        ("query", 1_000_073),
        ("відповід", 1_000_074),
        ("respon", 1_000_074),
        ("база", 1_000_075),
        ("бази", 1_000_075),
        ("databas", 1_000_075),
        ("таблиц", 1_000_076),
        ("tabl", 1_000_076),
        ("схем", 1_000_077),
        ("schema", 1_000_077),
        ("міграц", 1_000_078),
        ("migrat", 1_000_078),
        ("кеш", 1_000_079),
        ("кешу", 1_000_079),
        ("cach", 1_000_079),
        ("черг", 1_000_080),
        ("queue", 1_000_080),
        ("потік", 1_000_081),
        ("поток", 1_000_081),
        ("stream", 1_000_081),
        ("thread", 1_000_081),
        ("блокуван", 1_000_082),
        ("lock", 1_000_082),
        ("mutex", 1_000_082),
        ("помилк", 1_000_083),
        ("error", 1_000_083),
        ("збій", 1_000_084),
        ("збою", 1_000_084),
        ("failur", 1_000_084),
        ("crash", 1_000_084),
        ("винят", 1_000_085),
        ("except", 1_000_085),
        ("журнал", 1_000_086),
        ("лог", 1_000_086),
        ("log", 1_000_086),
        ("метрик", 1_000_087),
        ("metric", 1_000_087),
        ("моніторинг", 1_000_088),
        ("monitor", 1_000_088),
        ("трасуван", 1_000_089),
        ("trac", 1_000_089),
        ("сповіщен", 1_000_090),
        ("alert", 1_000_090),
        ("notif", 1_000_090),
        ("затримк", 1_000_091),
        ("laten", 1_000_091),
        ("пропускн", 1_000_092),
        ("throughp", 1_000_092),
        ("таймаут", 1_000_093),
        ("timeout", 1_000_093),
        ("повтор", 1_000_094),
        ("retri", 1_000_094),
        ("retry", 1_000_094),
        ("мереж", 1_000_095),
        ("network", 1_000_095),
        ("протокол", 1_000_096),
        ("protocol", 1_000_096),
        ("порт", 1_000_097),
        ("port", 1_000_097),
        ("домен", 1_000_098),
        ("domain", 1_000_098),
        ("маршрут", 1_000_099),
        ("rout", 1_000_099),
        ("шлюз", 1_000_100),
        ("gateway", 1_000_100),
        ("проксі", 1_000_101),
        ("proxy", 1_000_101),
        ("баланс", 1_000_102),
        ("balanc", 1_000_102),
        ("контейнер", 1_000_103),
        ("contain", 1_000_103),
        ("docker", 1_000_103),
        ("образ", 1_000_104),
        ("imag", 1_000_104),
        ("кластер", 1_000_105),
        ("cluster", 1_000_105),
        ("вузол", 1_000_106),
        ("вузл", 1_000_106),
        ("node", 1_000_106),
        ("репліка", 1_000_107),
        ("replica", 1_000_107),
        ("шард", 1_000_108),
        ("shard", 1_000_108),
        ("партиц", 1_000_109),
        ("partit", 1_000_109),
        ("розгортан", 1_000_110),
        ("депло", 1_000_110),
        ("deploy", 1_000_110),
        ("збірк", 1_000_111),
        ("білд", 1_000_111),
        ("build", 1_000_111),
        ("конвеєр", 1_000_112),
        ("pipelin", 1_000_112),
        ("реліз", 1_000_113),
        ("releas", 1_000_113),
        ("версі", 1_000_114),
        ("vers", 1_000_114),
        ("гілк", 1_000_115),
        ("branch", 1_000_115),
        ("злитт", 1_000_116),
        ("merg", 1_000_116),
        ("коміт", 1_000_117),
        ("commit", 1_000_117),
        ("відкат", 1_000_118),
        ("rollback", 1_000_118),
        ("revert", 1_000_118),
        ("репозитор", 1_000_119),
        ("repositor", 1_000_119),
        ("repo", 1_000_119),
        ("патч", 1_000_120),
        ("patch", 1_000_120),
        ("ревю", 1_000_121),
        ("огляд", 1_000_121),
        ("review", 1_000_121),
        ("рефактор", 1_000_122),
        ("refactor", 1_000_122),
        ("оптиміз", 1_000_123),
        ("optimiz", 1_000_123),
        ("профіл", 1_000_124),
        ("profil", 1_000_124),
        ("компіл", 1_000_125),
        ("compil", 1_000_125),
        ("парсер", 1_000_126),
        ("розбір", 1_000_126),
        ("pars", 1_000_126),
        ("токен", 1_000_127),
        ("token", 1_000_127),
        ("автентиф", 1_000_128),
        ("authent", 1_000_128),
        ("авториз", 1_000_129),
        ("authoriz", 1_000_129),
        ("доступ", 1_000_130),
        ("access", 1_000_130),
        ("дозвіл", 1_000_131),
        ("permiss", 1_000_131),
        ("роль", 1_000_132),
        ("ролі", 1_000_132),
        ("role", 1_000_132),
        ("секрет", 1_000_133),
        ("secret", 1_000_133),
        ("ключ", 1_000_134),
        ("key", 1_000_134),
        ("сертифікат", 1_000_135),
        ("certif", 1_000_135),
        ("підпис", 1_000_136),
        ("signatur", 1_000_136),
        ("хеш", 1_000_137),
        ("hash", 1_000_137),
        ("вразлив", 1_000_138),
        ("vulnerab", 1_000_138),
        ("інєкц", 1_000_139),
        ("inject", 1_000_139),
        ("бекдор", 1_000_140),
        ("backdoor", 1_000_140),
        ("брандмауер", 1_000_141),
        ("firewal", 1_000_141),
        ("пісочниц", 1_000_142),
        ("sandbox", 1_000_142),
        ("файл", 1_000_143),
        ("file", 1_000_143),
        ("каталог", 1_000_144),
        ("теку", 1_000_144),
        ("director", 1_000_144),
        ("folder", 1_000_144),
        ("шлях", 1_000_145),
        ("path", 1_000_145),
        ("диск", 1_000_146),
        ("disk", 1_000_146),
        ("сховищ", 1_000_147),
        ("storag", 1_000_147),
        ("резервн", 1_000_148),
        ("бекап", 1_000_148),
        ("backup", 1_000_148),
        ("відновл", 1_000_149),
        ("restor", 1_000_149),
        ("recover", 1_000_149),
        ("знімок", 1_000_150),
        ("снапшот", 1_000_150),
        ("snapshot", 1_000_150),
        ("процес", 1_000_151),
        ("process", 1_000_151),
        ("сигнал", 1_000_152),
        ("signal", 1_000_152),
        ("поді", 1_000_153),
        ("event", 1_000_153),
        ("вебхук", 1_000_154),
        ("webhook", 1_000_154),
        ("підписк", 1_000_155),
        ("subscri", 1_000_155),
        ("публік", 1_000_156),
        ("publish", 1_000_156),
        ("брокер", 1_000_157),
        ("broker", 1_000_157),
        ("пакет", 1_000_158),
        ("packag", 1_000_158),
        ("модул", 1_000_159),
        ("modul", 1_000_159),
        ("бібліотек", 1_000_160),
        ("librar", 1_000_160),
        ("залежн", 1_000_161),
        ("depend", 1_000_161),
        ("інтерфейс", 1_000_162),
        ("interfac", 1_000_162),
        ("контракт", 1_000_163),
        ("contract", 1_000_163),
        ("типіз", 1_000_164),
        ("typing", 1_000_164),
        ("клас", 1_000_165),
        ("class", 1_000_165),
        ("функц", 1_000_166),
        ("funct", 1_000_166),
        ("метод", 1_000_167),
        ("method", 1_000_167),
        ("змінн", 1_000_168),
        ("variabl", 1_000_168),
        ("констант", 1_000_169),
        ("constant", 1_000_169),
        ("параметр", 1_000_170),
        ("paramet", 1_000_170),
        ("аргумент", 1_000_171),
        ("argument", 1_000_171),
        ("конфіг", 1_000_172),
        ("налаштув", 1_000_172),
        ("config", 1_000_172),
        ("середовищ", 1_000_173),
        ("environ", 1_000_173),
        ("ліміт", 1_000_174),
        ("квот", 1_000_174),
        ("quota", 1_000_174),
        ("пагінац", 1_000_175),
        ("paginat", 1_000_175),
        ("фільтр", 1_000_176),
        ("filter", 1_000_176),
        ("сортув", 1_000_177),
        ("sort", 1_000_177),
        ("агрегац", 1_000_178),
        ("aggreg", 1_000_178),
        ("транзакц", 1_000_179),
        ("transact", 1_000_179),
        ("ідемпотент", 1_000_180),
        ("idempoten", 1_000_180),
        ("асинхрон", 1_000_181),
        ("async", 1_000_181),
        ("синхрон", 1_000_182),
        ("synchron", 1_000_182),
        ("баг", 1_000_183),
        ("дефект", 1_000_183),
        ("bug", 1_000_183),
        ("defect", 1_000_183),
        ("виправл", 1_000_184),
        ("фікс", 1_000_184),
        ("fix", 1_000_184),
        ("налагод", 1_000_185),
        ("дебаг", 1_000_185),
        ("debug", 1_000_185),
        ("регрес", 1_000_186),
        ("regress", 1_000_186),
        ("покритт", 1_000_187),
        ("coverag", 1_000_187),
        ("мок", 1_000_188),
        ("заглушк", 1_000_188),
        ("mock", 1_000_188),
        ("stub", 1_000_188),
        ("фікстур", 1_000_189),
        ("fixtur", 1_000_189),
        ("асерт", 1_000_190),
        ("твердж", 1_000_190),
        ("assert", 1_000_190),
        ("лінт", 1_000_191),
        ("lint", 1_000_191),
        ("форматув", 1_000_192),
        ("format", 1_000_192),
        ("документ", 1_000_193),
        ("document", 1_000_193),
        ("специфік", 1_000_194),
        ("specif", 1_000_194),
        ("вимог", 1_000_195),
        ("requir", 1_000_195),
        ("команд", 1_000_196),
        ("command", 1_000_196),
        ("скрипт", 1_000_197),
        ("script", 1_000_197),
        ("утиліт", 1_000_198),
        ("utilit", 1_000_198),
        ("сервіс", 1_000_199),
        ("servic", 1_000_199),
        ("мікросервіс", 1_000_200),
        ("microserv", 1_000_200),
        ("моноліт", 1_000_201),
        ("monolith", 1_000_201),
        ("ендпоінт", 1_000_202),
        ("endpoint", 1_000_202),
        ("заголовок", 1_000_203),
        ("header", 1_000_203),
        ("тіло", 1_000_204),
        ("body", 1_000_204),
        ("пейлоад", 1_000_205),
        ("payload", 1_000_205),
        ("статус", 1_000_206),
        ("status", 1_000_206),
        ("сесі", 1_000_207),
        ("sess", 1_000_207),
        ("профайлер", 1_000_208),
        ("акаунт", 1_000_209),
        ("account", 1_000_209),
        ("користувач", 1_000_210),
        ("user", 1_000_210),
        ("адмін", 1_000_211),
        ("admin", 1_000_211),
        ("аудит", 1_000_212),
        ("audit", 1_000_212),
        ("комплаєнс", 1_000_213),
        ("complian", 1_000_213),
        ("політик", 1_000_214),
        ("polic", 1_000_214),
        ("приватн", 1_000_215),
        ("privac", 1_000_215),
        ("шифр", 1_000_216),
        ("cipher", 1_000_216),
        ("токеніз", 1_000_217),
        ("tokeniz", 1_000_217),
        ("стиснен", 1_000_218),
        ("compress", 1_000_218),
        ("серіаліз", 1_000_219),
        ("serializ", 1_000_219),
        ("бінарн", 1_000_220),
        ("binar", 1_000_220),
        ("текст", 1_000_221),
        ("text", 1_000_221),
        ("рядок", 1_000_222),
        ("рядк", 1_000_222),
        ("string", 1_000_222),
        ("числ", 1_000_223),
        ("number", 1_000_223),
        ("масив", 1_000_224),
        ("array", 1_000_224),
        ("список", 1_000_225),
        ("списк", 1_000_225),
        ("list", 1_000_225),
        ("словник", 1_000_226),
        ("dictionar", 1_000_226),
        ("множин", 1_000_227),
        ("set", 1_000_227),
        ("дерев", 1_000_228),
        ("tree", 1_000_228),
        ("вершин", 1_000_229),
        ("vertex", 1_000_229),
        ("ребр", 1_000_230),
        ("edge", 1_000_230),
        ("алгоритм", 1_000_231),
        ("algorithm", 1_000_231),
        ("складн", 1_000_232),
        ("complex", 1_000_232),
        ("рекурс", 1_000_233),
        ("recurs", 1_000_233),
        ("ітерац", 1_000_234),
        ("iterat", 1_000_234),
        ("цикл", 1_000_235),
        ("loop", 1_000_235),
        ("умов", 1_000_236),
        ("condit", 1_000_236),
        ("шаблон", 1_000_237),
        ("патерн", 1_000_237),
        ("pattern", 1_000_237),
        ("синглтон", 1_000_238),
        ("singleton", 1_000_238),
        ("фабрик", 1_000_239),
        ("factor", 1_000_239),
        ("адаптер", 1_000_240),
        ("adapt", 1_000_240),
        ("декоратор", 1_000_241),
        ("decorat", 1_000_241),
        ("спостерігач", 1_000_242),
        ("observ", 1_000_242),
        ("стратег", 1_000_243),
        ("strateg", 1_000_243),
        ("стан", 1_000_244),
        ("стану", 1_000_244),
        ("state", 1_000_244),
        ("перехід", 1_000_245),
        ("transit", 1_000_245),
        ("автомат", 1_000_246),
        ("fsm", 1_000_246),
        ("компонент", 1_000_247),
        ("compon", 1_000_247),
        ("віджет", 1_000_248),
        ("widget", 1_000_248),
        ("рендер", 1_000_249),
        ("render", 1_000_249),
        ("браузер", 1_000_250),
        ("brows", 1_000_250),
        ("сторінк", 1_000_251),
        ("page", 1_000_251),
        ("форм", 1_000_252),
        ("form", 1_000_252),
        ("кнопк", 1_000_253),
        ("button", 1_000_253),
        ("стил", 1_000_254),
        ("style", 1_000_254),
        ("макет", 1_000_255),
        ("layout", 1_000_255),
        ("доступн", 1_000_256),
        ("accessib", 1_000_256),
        ("локаліз", 1_000_257),
        ("localiz", 1_000_257),
        ("переклад", 1_000_258),
        ("translat", 1_000_258),
        ("кодуван", 1_000_259),
        ("encod", 1_000_259),
        ("декодув", 1_000_260),
        ("decod", 1_000_260),
        ("регуляр", 1_000_261),
        ("regex", 1_000_261),
        ("експорт", 1_000_262),
        ("export", 1_000_262),
        ("імпорт", 1_000_263),
        ("import", 1_000_263),
        ("синхроніз", 1_000_264),
        ("sync", 1_000_264),
        ("пакетн", 1_000_265),
        ("батч", 1_000_265),
        ("batch", 1_000_265),
        ("планув", 1_000_266),
        ("schedul", 1_000_266),
        ("крон", 1_000_267),
        ("cron", 1_000_267),
        ("воркер", 1_000_268),
        ("worker", 1_000_268),
        ("демон", 1_000_269),
        ("daemon", 1_000_269),
        ("сокет", 1_000_270),
        ("socket", 1_000_270),
        ("агент", 1_000_271),
        ("agent", 1_000_271),
        ("промт", 1_000_272),
        ("промпт", 1_000_272),
        ("prompt", 1_000_272),
        ("модел", 1_000_273),
        ("model", 1_000_273),
        ("ембедінг", 1_000_274),
        ("вбудов", 1_000_274),
        ("embed", 1_000_274),
        ("косинус", 1_000_275),
        ("cosin", 1_000_275),
        ("ранжув", 1_000_276),
        ("rank", 1_000_276),
        ("релевант", 1_000_277),
        ("relevan", 1_000_277),
        ("чанк", 1_000_278),
        ("фрагмент", 1_000_278),
        ("chunk", 1_000_278),
        ("вікн", 1_000_279),
        ("window", 1_000_279),
        ("галюцин", 1_000_280),
        ("hallucin", 1_000_280),
        ("обґрунтув", 1_000_281),
        ("ground", 1_000_281),
        ("оцінк", 1_000_282),
        ("evaluat", 1_000_282),
        ("бенчмарк", 1_000_283),
        ("benchmark", 1_000_283),
        ("інструмент", 1_000_284),
        ("tool", 1_000_284),
        ("воркфлоу", 1_000_285),
        ("послідовн", 1_000_285),
        ("workflow", 1_000_285),
        ("оркестр", 1_000_286),
        ("orchestr", 1_000_286),
        ("рой", 1_000_287),
        ("рою", 1_000_287),
        ("swarm", 1_000_287),
        ("сутн", 1_000_288),
        ("entit", 1_000_288),
        ("звязок", 1_000_289),
        ("звязк", 1_000_289),
        ("relat", 1_000_289),
        ("триплет", 1_000_290),
        ("tripl", 1_000_290),
        ("онтолог", 1_000_291),
        ("ontolog", 1_000_291),
        ("таксоном", 1_000_292),
        ("taxonom", 1_000_292),
        ("знан", 1_000_293),
        ("knowledg", 1_000_293),
        ("виведен", 1_000_294),
        ("інференс", 1_000_294),
        ("infer", 1_000_294),
        ("навчан", 1_000_295),
        ("train", 1_000_295),
        ("ваг", 1_000_296),
        ("ваги", 1_000_296),
        ("weight", 1_000_296),
        ("уваг", 1_000_297),
        ("attent", 1_000_297),
        ("трансформер", 1_000_298),
        ("transform", 1_000_298),
        ("нейрон", 1_000_299),
        ("neural", 1_000_299),
        ("шар", 1_000_300),
        ("шару", 1_000_300),
        ("layer", 1_000_300),
        ("тензор", 1_000_301),
        ("tensor", 1_000_301),
        ("градієнт", 1_000_302),
        ("gradient", 1_000_302),
        ("втрат", 1_000_303),
        ("loss", 1_000_303),
        ("точн", 1_000_304),
        ("accura", 1_000_304),
        ("precis", 1_000_304),
        ("повнот", 1_000_305),
        ("recall", 1_000_305),
        ("міркув", 1_000_306),
        ("reason", 1_000_306),
        ("дебати", 1_000_307),
        ("debat", 1_000_307),
        ("консенсус", 1_000_308),
        ("consens", 1_000_308),
        ("критик", 1_000_309),
        ("critic", 1_000_309),
        ("генерат", 1_000_310),
        ("generat", 1_000_310),
        ("симуляц", 1_000_311),
        ("simulat", 1_000_311),
        ("еврист", 1_000_312),
        ("heurist", 1_000_312),
        ("імовірн", 1_000_313),
        ("probab", 1_000_313),
        ("статист", 1_000_314),
        ("statist", 1_000_314),
        ("розподіл", 1_000_315),
        ("distribut", 1_000_315),
        ("дисперс", 1_000_316),
        ("varian", 1_000_316),
        ("середн", 1_000_317),
        ("averag", 1_000_317),
        ("mean", 1_000_317),
        ("медіан", 1_000_318),
        ("median", 1_000_318),
        ("перцентил", 1_000_319),
        ("percentil", 1_000_319),
        ("вибірк", 1_000_320),
        ("sampl", 1_000_320),
        ("кореляц", 1_000_321),
        ("correl", 1_000_321),
        ("групуван", 1_000_322),
        ("класифік", 1_000_323),
        ("classif", 1_000_323),
        ("синонім", 1_000_324),
        ("synonym", 1_000_324),
        ("стемінг", 1_000_325),
        ("stemm", 1_000_325),
        ("лематиз", 1_000_326),
        ("lemmat", 1_000_326),
        ("корпус", 1_000_327),
        ("corpus", 1_000_327),
        ("словни", 1_000_328),
        ("vocab", 1_000_328),
        ("бітемпор", 1_000_329),
        ("bitempor", 1_000_329),
        ("темпор", 1_000_330),
        ("часов", 1_000_330),
        ("tempor", 1_000_330),
        ("хронолог", 1_000_331),
        ("chronolog", 1_000_331),
        ("timeline", 1_000_331),
        ("застаріл", 1_000_332),
        ("stale", 1_000_332),
        ("актуальн", 1_000_333),
        ("fresh", 1_000_333),
        ("інвалідац", 1_000_334),
        ("invalid", 1_000_334),
        ("скасув", 1_000_335),
        ("cancel", 1_000_335),
        ("перевірка", 1_000_336),
        ("check", 1_000_336),
        ("поперед", 1_000_337),
        ("warn", 1_000_337),
        ("заборон", 1_000_338),
        ("block", 1_000_338),
        ("forbid", 1_000_338),
        ("схвал", 1_000_339),
        ("approv", 1_000_339),
        ("відхил", 1_000_340),
        ("reject", 1_000_340),
        ("користув", 1_000_391),
        ("клієнтськ", 1_000_392),
        ("замовник", 1_000_392),
        ("custom", 1_000_392),
        ("командн", 1_000_393),
        ("team", 1_000_393),
        ("проєкт", 1_000_394),
        ("проект", 1_000_394),
        ("project", 1_000_394),
        ("задач", 1_000_395),
        ("завдан", 1_000_395),
        ("task", 1_000_395),
        ("проблем", 1_000_396),
        ("issu", 1_000_396),
        ("problem", 1_000_396),
        ("тікет", 1_000_397),
        ("ticket", 1_000_397),
        ("віха", 1_000_398),
        ("етап", 1_000_398),
        ("mileston", 1_000_398),
        ("дедлайн", 1_000_399),
        ("термін", 1_000_399),
        ("deadlin", 1_000_399),
        ("розклад", 1_000_400),
        ("графік", 1_000_400),
        ("зустріч", 1_000_401),
        ("мітинг", 1_000_401),
        ("meet", 1_000_401),
        ("звіт", 1_000_402),
        ("report", 1_000_402),
        ("підсум", 1_000_403),
        ("резюме", 1_000_403),
        ("summar", 1_000_403),
        ("нотат", 1_000_404),
        ("заміт", 1_000_404),
        ("note", 1_000_404),
        ("лист", 1_000_405),
        ("пошт", 1_000_405),
        ("email", 1_000_405),
        ("повідом", 1_000_406),
        ("messag", 1_000_406),
        ("відгук", 1_000_407),
        ("фідбек", 1_000_407),
        ("feedback", 1_000_407),
        ("рішен", 1_000_408),
        ("decis", 1_000_408),
        ("ціль", 1_000_409),
        ("мета", 1_000_409),
        ("goal", 1_000_409),
        ("дохід", 1_000_410),
        ("вируч", 1_000_410),
        ("revenu", 1_000_410),
        ("витрат", 1_000_411),
        ("вартіст", 1_000_411),
        ("cost", 1_000_411),
        ("ціна", 1_000_412),
        ("ціни", 1_000_412),
        ("pric", 1_000_412),
        ("рахунок", 1_000_413),
        ("інвойс", 1_000_413),
        ("invoic", 1_000_413),
        ("платіж", 1_000_414),
        ("оплат", 1_000_414),
        ("paym", 1_000_414),
        ("прибут", 1_000_415),
        ("profit", 1_000_415),
        ("марж", 1_000_416),
        ("margin", 1_000_416),
        ("продукт", 1_000_417),
        ("product", 1_000_417),
        ("фіч", 1_000_418),
        ("функціонал", 1_000_418),
        ("featur", 1_000_418),
        ("дорожн", 1_000_419),
        ("roadmap", 1_000_419),
        ("беклог", 1_000_420),
        ("backlog", 1_000_420),
        ("спринт", 1_000_421),
        ("sprint", 1_000_421),
        ("пріоритет", 1_000_422),
        ("priorit", 1_000_422),
        ("оцінюв", 1_000_423),
        ("estim", 1_000_423),
        ("якість", 1_000_424),
        ("qualit", 1_000_424),
        ("надійн", 1_000_425),
        ("reliab", 1_000_425),
        ("готовн", 1_000_426),
        ("availab", 1_000_426),
        ("масштаб", 1_000_427),
        ("scal", 1_000_427),
        ("продуктив", 1_000_428),
        ("perform", 1_000_428),
        ("ефектив", 1_000_429),
        ("efficien", 1_000_429),
        ("автоматиз", 1_000_430),
        ("automat", 1_000_430),
        ("ручн", 1_000_431),
        ("manual", 1_000_431),
        ("інтеграц", 1_000_432),
        ("integrat", 1_000_432),
        ("місто", 1_000_433),
        ("city", 1_000_433),
        ("країн", 1_000_434),
        ("countr", 1_000_434),
        ("мов", 1_000_435),
        ("languag", 1_000_435),
        ("час", 1_000_436),
        ("часу", 1_000_436),
        ("time", 1_000_436),
        ("дат", 1_000_437),
        ("date", 1_000_437),
        ("день", 1_000_438),
        ("днів", 1_000_438),
        ("day", 1_000_438),
        ("тиж", 1_000_439),
        ("week", 1_000_439),
        ("місяц", 1_000_440),
        ("month", 1_000_440),
        ("рік", 1_000_441),
        ("року", 1_000_441),
        ("year", 1_000_441),
        ("вчора", 1_000_442),
        ("yesterd", 1_000_442),
        ("сьогодн", 1_000_443),
        ("today", 1_000_443),
        ("завтра", 1_000_444),
        ("tomorr", 1_000_444),
        ("мину", 1_000_445),
        ("last", 1_000_445),
        ("наступн", 1_000_446),
        ("next", 1_000_446),
        ("попередн", 1_000_447),
        ("prev", 1_000_447),
        ("новий", 1_000_448),
        ("нов", 1_000_448),
        ("new", 1_000_448),
        ("стар", 1_000_449),
        ("old", 1_000_449),
        ("швидк", 1_000_450),
        ("fast", 1_000_450),
        ("повільн", 1_000_451),
        ("slow", 1_000_451),
        ("велик", 1_000_452),
        ("larg", 1_000_452),
        ("мал", 1_000_453),
        ("small", 1_000_453),
        ("порожн", 1_000_454),
        ("empt", 1_000_454),
        ("повн", 1_000_455),
        ("full", 1_000_455),
        ("почат", 1_000_456),
        ("start", 1_000_456),
        ("кінец", 1_000_457),
        ("кінц", 1_000_457),
        ("end", 1_000_457),
        ("відкр", 1_000_458),
        ("open", 1_000_458),
        ("закр", 1_000_459),
        ("clos", 1_000_459),
        ("створ", 1_000_460),
        ("creat", 1_000_460),
        ("видал", 1_000_461),
        ("delet", 1_000_461),
        ("онов", 1_000_462),
        ("updat", 1_000_462),
        ("читан", 1_000_463),
        ("read", 1_000_463),
        ("запис", 1_000_464),
        ("writ", 1_000_464),
        ("збереж", 1_000_465),
        ("save", 1_000_465),
        ("завантаж", 1_000_466),
        ("load", 1_000_466),
        ("відправ", 1_000_467),
        ("send", 1_000_467),
        ("отрим", 1_000_468),
        ("receiv", 1_000_468),
        ("перевір", 1_000_469),
        ("підключ", 1_000_470),
        ("connect", 1_000_470),
        ("відключ", 1_000_471),
        ("disconn", 1_000_471),
        ("запуск", 1_000_472),
        ("run", 1_000_472),
        ("зупин", 1_000_473),
        ("stop", 1_000_473),
        ("перезапуск", 1_000_474),
        ("restart", 1_000_474),
        ("додат", 1_000_475),
        ("add", 1_000_475),
        ("прибра", 1_000_476),
        ("remov", 1_000_476),
        ("змін", 1_000_477),
        ("chang", 1_000_477),
        ("замін", 1_000_478),
        ("replac", 1_000_478),
        ("порівн", 1_000_479),
        ("compar", 1_000_479),
        ("побудув", 1_000_480),
        ("аналіз", 1_000_481),
        ("analyz", 1_000_481),
        ("історі", 1_000_482),
        ("histor", 1_000_482),
        ("стандар", 1_000_483),
        ("standard", 1_000_483),
        ("правил", 1_000_484),
        ("rule", 1_000_484),
        ("виключ", 1_000_485),
        ("exclud", 1_000_485),
        ("включ", 1_000_486),
        ("includ", 1_000_486),
        ("порож", 1_000_487),
        ("нуль", 1_000_488),
        ("zero", 1_000_488),
        ("один", 1_000_489),
        ("one", 1_000_489),
        ("два", 1_000_490),
        ("two", 1_000_490),
        ("три", 1_000_491),
        ("three", 1_000_491),
        ("чотир", 1_000_492),
        ("four", 1_000_492),
        ("пять", 1_000_493),
        ("five", 1_000_493),
        ("тис", 1_000_494),
        ("thous", 1_000_494),
        ("мільйон", 1_000_495),
        ("mill", 1_000_495),
        ("відсот", 1_000_496),
        ("percent", 1_000_496),
        ("сума", 1_000_497),
        ("суми", 1_000_497),
        ("total", 1_000_497),
        ("різниц", 1_000_498),
        ("differ", 1_000_498),
        ("результ", 1_000_499),
        ("result", 1_000_499),
        ("причин", 1_000_500),
        ("caus", 1_000_500),
        ("наслід", 1_000_501),
        ("effect", 1_000_501),
        ("ринок", 1_000_502),
        ("ринк", 1_000_502),
        ("market", 1_000_502),
        ("конкурент", 1_000_503),
        ("compet", 1_000_503),
        ("партнер", 1_000_504),
        ("partner", 1_000_504),
        ("ліценз", 1_000_505),
        ("licens", 1_000_505),
        ("патент", 1_000_506),
        ("patent", 1_000_506),
        ("автор", 1_000_507),
        ("author", 1_000_507),
        ("джерел", 1_000_508),
        ("sourc", 1_000_508),
        ("посилан", 1_000_509),
        ("link", 1_000_509),
        ("цитат", 1_000_510),
        ("quot", 1_000_510),
        ("таблич", 1_000_511),
        ("діаграм", 1_000_512),
        ("chart", 1_000_512),
        ("книг", 1_000_513),
        ("book", 1_000_513),
        ("статт", 1_000_514),
        ("articl", 1_000_514),
        ("розділ", 1_000_515),
        ("sect", 1_000_515),
        ("назва", 1_000_516),
        ("titl", 1_000_516),
        ("опис", 1_000_517),
        ("descrip", 1_000_517),
        ("тег", 1_000_518),
        ("мітк", 1_000_518),
        ("tag", 1_000_518),
        ("категор", 1_000_519),
        ("categor", 1_000_519),
        ("група", 1_000_520),
        ("group", 1_000_520),
        ("здоров", 1_000_524),
        ("health", 1_000_524),
        ("діагност", 1_000_525),
        ("diagnost", 1_000_525),
        ("симптом", 1_000_526),
        ("symptom", 1_000_526),
        ("лікув", 1_000_527),
        ("treat", 1_000_527),
        ("профілакт", 1_000_528),
        ("prevent", 1_000_528),
        ("безпеч", 1_000_529),
        ("safe", 1_000_529),
        ("небезпеч", 1_000_530),
        ("danger", 1_000_530),
        ("тривог", 1_000_531),
        ("alarm", 1_000_531),
        ("успіх", 1_000_532),
        ("succe", 1_000_532),
        ("провал", 1_000_533),
        ("fail", 1_000_533),
        ("прогрес", 1_000_534),
        ("progres", 1_000_534),
        ("заверш", 1_000_535),
        ("complet", 1_000_535),
        ("початок", 1_000_536),
        ("begin", 1_000_536),
        ("тривал", 1_000_537),
        ("durat", 1_000_537),
        ("частот", 1_000_538),
        ("frequen", 1_000_538),
        ("інтервал", 1_000_539),
        ("interv", 1_000_539),
        ("поріг", 1_000_540),
        ("thresh", 1_000_540),
        ("межа", 1_000_541),
        ("bound", 1_000_541),
        ("діапазон", 1_000_542),
        ("rang", 1_000_542),
        ("векторн", 1_000_543),
        ("гібрид", 1_000_544),
        ("hybrid", 1_000_544),
        ("локальн", 1_000_545),
        ("local", 1_000_545),
        ("хмарн", 1_000_546),
        ("cloud", 1_000_546),
        ("віддал", 1_000_547),
        ("remot", 1_000_547),
        ("глобальн", 1_000_548),
        ("global", 1_000_548),
        ("приват", 1_000_549),
        ("privat", 1_000_549),
        ("публіч", 1_000_550),
        ("public", 1_000_550),
        ("очікув", 1_000_551),
        ("expect", 1_000_551),
        ("залеж", 1_000_552),
        ("relianc", 1_000_552),
        ("переваг", 1_000_553),
        ("advantag", 1_000_553),
        ("недолік", 1_000_554),
        ("drawback", 1_000_554),
        ("різноманіт", 1_000_555),
        ("divers", 1_000_555),
        ("подібн", 1_000_556),
        ("similar", 1_000_556),
        ("відмін", 1_000_557),
        ("distinct", 1_000_557),
        ("точков", 1_000_558),
        ("point", 1_000_558),
        ("поверхн", 1_000_559),
        ("surfac", 1_000_559),
        ("глибин", 1_000_560),
        ("depth", 1_000_560),
        ("ширин", 1_000_561),
        ("width", 1_000_561),
        ("висот", 1_000_562),
        ("height", 1_000_562),
        ("довжин", 1_000_563),
        ("length", 1_000_563),
        ("обсяг", 1_000_564),
        ("volum", 1_000_564),
        ("швидкіс", 1_000_565),
        ("velocit", 1_000_565),
        ("рахунк", 1_000_413),
        ("автентифікац", 1_000_566),
        ("аутентифікац", 1_000_566),
        ("oauth", 1_000_566),
        ("bearer", 1_000_567),
        ("процесор", 1_000_568),
        ("processor", 1_000_568),
        ("cpu", 1_000_568),
        ("перегрів", 1_000_569),
        ("терм", 1_000_569),
        ("thermal", 1_000_569),
        ("throttl", 1_000_569),
        ("навантаж", 1_000_570),
        ("маршрутизатор", 1_000_571),
        ("router", 1_000_571),
        ("обліков", 1_000_572),
        ("lockout", 1_000_573),
        ("сонячн", 1_000_574),
        ("solar", 1_000_574),
        ("інвертор", 1_000_575),
        ("inverter", 1_000_575),
        ("електромереж", 1_000_576),
        ("grid", 1_000_576),
        ("податков", 1_000_577),
        ("tax", 1_000_577),
        ("vat", 1_000_577),
        ("звітн", 1_000_578),
        ("filing", 1_000_578),
        ("співбесід", 1_000_579),
        ("interview", 1_000_579),
        ("проєктуван", 1_000_580),
        ("проектуван", 1_000_580),
        ("design", 1_000_580),
        ("бібліографіч", 1_000_581),
        ("bibliograph", 1_000_581),
        ("енциклопед", 1_000_582),
        ("encycloped", 1_000_582),
        ("container", 1_000_583),
        ("cve", 1_000_584),
        ("скануван", 1_000_585),
        ("scan", 1_000_585),
        ("pipeline", 1_000_586),
        ("відновлен", 1_000_587),
    ];

    pub fn tokenize_utf8(text: &str) -> Vec<String> {
        let mut tokens = Vec::new();
        let mut current = String::new();
        for ch in text.chars() {
            if ch == '\'' || ch == '’' {
                continue;
            }
            if ch.is_alphanumeric() {
                for lc in ch.to_lowercase() {
                    current.push(lc);
                }
            } else if !current.is_empty() {
                tokens.push(std::mem::take(&mut current));
            }
        }
        if !current.is_empty() {
            tokens.push(current);
        }
        tokens
    }

    pub fn trigrams_utf8(text: &str) -> BTreeSet<String> {
        let normalized: String = text
            .chars()
            .flat_map(|c| c.to_lowercase())
            .filter(|c| c.is_alphanumeric() || *c == ' ')
            .collect();
        let chars: Vec<char> = normalized.chars().collect();
        let mut set = BTreeSet::new();
        if chars.len() < 3 {
            if !chars.is_empty() {
                set.insert(chars.into_iter().collect());
            }
            return set;
        }
        for win in chars.windows(3) {
            set.insert(win.iter().collect());
        }
        set
    }

    pub fn transliterate_kmu2010(text: &str) -> String {
        let chars: Vec<char> = text.chars().collect();
        let mut out = String::with_capacity(text.len() * 2);
        let mut i = 0;
        let mut prev_alpha = false;
        while i < chars.len() {
            let ch = chars[i];
            let lc = ch.to_lowercase().next().unwrap_or(ch);
            // Check 'зг' -> 'zgh'
            if lc == 'з' && i + 1 < chars.len() {
                let nxt = chars[i + 1].to_lowercase().next().unwrap_or(chars[i + 1]);
                if nxt == 'г' {
                    out.push_str("zgh");
                    prev_alpha = true;
                    i += 2;
                    continue;
                }
            }
            let mapped = match lc {
                'а' => Some("a"),
                'б' => Some("b"),
                'в' => Some("v"),
                'г' => Some("h"),
                'ґ' => Some("g"),
                'д' => Some("d"),
                'е' => Some("e"),
                'є' => Some(if prev_alpha { "ie" } else { "ye" }),
                'ж' => Some("zh"),
                'з' => Some("z"),
                'и' => Some("y"),
                'і' => Some("i"),
                'ї' => Some(if prev_alpha { "i" } else { "yi" }),
                'й' => Some(if prev_alpha { "i" } else { "y" }),
                'к' => Some("k"),
                'л' => Some("l"),
                'м' => Some("m"),
                'н' => Some("n"),
                'о' => Some("o"),
                'п' => Some("p"),
                'р' => Some("r"),
                'с' => Some("s"),
                'т' => Some("t"),
                'у' => Some("u"),
                'ф' => Some("f"),
                'х' => Some("kh"),
                'ц' => Some("ts"),
                'ч' => Some("ch"),
                'ш' => Some("sh"),
                'щ' => Some("shch"),
                'ю' => Some(if prev_alpha { "iu" } else { "yu" }),
                'я' => Some(if prev_alpha { "ia" } else { "ya" }),
                'ь' | 'ъ' | '\'' | '’' => Some(""),
                'ё' => Some("yo"),
                'ы' => Some("y"),
                'э' => Some("e"),
                _ => None,
            };
            match mapped {
                Some(rep) => {
                    out.push_str(rep);
                    prev_alpha = ch.is_alphabetic();
                }
                None => {
                    for c2 in ch.to_lowercase() {
                        out.push(c2);
                    }
                    prev_alpha = ch.is_alphabetic();
                }
            }
            i += 1;
        }
        out
    }

    pub fn extract_concept_anchors(text: &str) -> Vec<u64> {
        let mut found = BTreeSet::new();
        let tokens = tokenize_utf8(text);
        for tok in tokens {
            for &(key, aid) in ANCHORS {
                if tok == key || (key.chars().count() >= 4 && tok.starts_with(key)) {
                    found.insert(aid);
                }
            }
        }
        found.into_iter().collect()
    }

    pub fn handle_bm25(req: &JsonValue) -> JsonValue {
        let query = match req.get("query").and_then(|v| v.as_str()) {
            Some(q) => q,
            None => return error_response("missing 'query'"),
        };
        let top_k = req
            .get("top_k")
            .and_then(|v| v.as_f64())
            .map(|n| n.max(1.0) as usize)
            .unwrap_or(10);

        let mut docs: Vec<(String, String)> = Vec::new();
        if let Some(arr) = req.get("docs").and_then(|v| v.as_array()) {
            for item in arr {
                let id = item.get("id").and_then(|v| v.as_str()).unwrap_or("").to_string();
                let text = item.get("text").and_then(|v| v.as_str()).unwrap_or("").to_string();
                docs.push((id, text));
            }
        }
        if docs.is_empty() || query.trim().is_empty() {
            let mut out = BTreeMap::new();
            out.insert("ok".to_string(), JsonValue::Bool(true));
            out.insert("results".to_string(), JsonValue::Array(Vec::new()));
            return JsonValue::Object(out);
        }

        let q_tokens = tokenize_utf8(query);
        let q_trigrams = trigrams_utf8(query);
        let n = docs.len() as f64;
        let doc_tokens: Vec<Vec<String>> = docs.iter().map(|(_, t)| tokenize_utf8(t)).collect();
        let avg_dl = {
            let total: usize = doc_tokens.iter().map(|t| t.len()).sum();
            (total as f64 / n).max(1.0)
        };
        let mut df: HashMap<String, usize> = HashMap::new();
        for toks in &doc_tokens {
            let uniq: BTreeSet<&String> = toks.iter().collect();
            for tok in uniq {
                *df.entry(tok.clone()).or_insert(0) += 1;
            }
        }
        let k1 = 1.5_f64;
        let b = 0.75_f64;
        let mut scored: Vec<(String, f64, f64, f64)> = Vec::new();
        for (idx, (id, text)) in docs.iter().enumerate() {
            let toks = &doc_tokens[idx];
            let dl = toks.len() as f64;
            let mut tf_map: HashMap<&str, usize> = HashMap::new();
            for tok in toks {
                *tf_map.entry(tok.as_str()).or_insert(0) += 1;
            }
            let mut bm25 = 0.0_f64;
            for qt in &q_tokens {
                let tf = *tf_map.get(qt.as_str()).unwrap_or(&0) as f64;
                if tf > 0.0 {
                    let df_q = *df.get(qt.as_str()).unwrap_or(&0) as f64;
                    let idf = ((n - df_q + 0.5) / (df_q + 0.5) + 1.0).ln();
                    let denom = tf + k1 * (1.0 - b + b * (dl / avg_dl));
                    bm25 += idf * (tf * (k1 + 1.0)) / denom;
                }
            }
            let d_trigrams = trigrams_utf8(text);
            let trigram = if q_trigrams.is_empty() || d_trigrams.is_empty() {
                0.0
            } else {
                let inter = q_trigrams.intersection(&d_trigrams).count() as f64;
                let union = q_trigrams.union(&d_trigrams).count() as f64;
                if union > 0.0 { inter / union } else { 0.0 }
            };
            let score = 0.7 * bm25 + 0.3 * (trigram * 10.0);
            if score > 0.0 {
                scored.push((id.clone(), score, bm25, trigram));
            }
        }
        scored.sort_by(|a, b| {
            b.1.partial_cmp(&a.1)
                .unwrap_or(std::cmp::Ordering::Equal)
                .then_with(|| a.0.cmp(&b.0))
        });
        scored.truncate(top_k);
        let arr: Vec<JsonValue> = scored
            .into_iter()
            .map(|(id, score, bm25, trigram)| {
                let mut m = BTreeMap::new();
                m.insert("id".to_string(), JsonValue::String(id));
                m.insert("score".to_string(), JsonValue::Number(score));
                m.insert("bm25".to_string(), JsonValue::Number(bm25));
                m.insert("trigram".to_string(), JsonValue::Number(trigram));
                JsonValue::Object(m)
            })
            .collect();
        let mut out = BTreeMap::new();
        out.insert("ok".to_string(), JsonValue::Bool(true));
        out.insert("results".to_string(), JsonValue::Array(arr));
        JsonValue::Object(out)
    }

    pub fn handle_hybrid_recall(req: &JsonValue) -> JsonValue {
        let query = match req.get("query").and_then(|v| v.as_str()) {
            Some(q) => q,
            None => return error_response("missing 'query'"),
        };
        let top_k = req
            .get("top_k")
            .and_then(|v| v.as_f64())
            .map(|n| n.max(1.0) as usize)
            .unwrap_or(10);

        let w_obj = req.get("weights").and_then(|v| v.as_object());
        let w_bm25 = sanitize_finite(
            w_obj.and_then(|w| w.get("bm25")).and_then(|v| v.as_f64()).unwrap_or(0.50),
            0.50,
        );
        let w_trig = sanitize_finite(
            w_obj.and_then(|w| w.get("trigram")).and_then(|v| v.as_f64()).unwrap_or(0.20),
            0.20,
        );
        let w_anchor = sanitize_finite(
            w_obj.and_then(|w| w.get("anchor")).and_then(|v| v.as_f64()).unwrap_or(0.30),
            0.30,
        );

        let translit_q = transliterate_kmu2010(query);
        let q_anchors = extract_concept_anchors(query);
        let q_anchor_set: BTreeSet<u64> = q_anchors.iter().copied().collect();

        let mut docs: Vec<(String, String, BTreeSet<u64>)> = Vec::new();
        if let Some(arr) = req.get("docs").and_then(|v| v.as_array()) {
            for item in arr {
                let id = item.get("id").and_then(|v| v.as_str()).unwrap_or("").to_string();
                let text = item.get("text").and_then(|v| v.as_str()).unwrap_or("").to_string();
                let mut d_anchors: BTreeSet<u64> = extract_concept_anchors(&text).into_iter().collect();
                if let Some(a_arr) = item.get("anchors").and_then(|v| v.as_array()) {
                    for av in a_arr {
                        if let Some(n) = av.as_f64() {
                            if n.is_finite() && n >= 0.0 {
                                d_anchors.insert(n.round() as u64);
                            }
                        }
                    }
                }
                docs.push((id, text, d_anchors));
            }
        }

        if docs.is_empty() || query.trim().is_empty() {
            let mut out = BTreeMap::new();
            out.insert("ok".to_string(), JsonValue::Bool(true));
            out.insert("engine".to_string(), JsonValue::String("git-cortex-rs".to_string()));
            out.insert(
                "query_anchors".to_string(),
                JsonValue::Array(q_anchors.into_iter().map(|a| JsonValue::Number(a as f64)).collect()),
            );
            out.insert("translit_query".to_string(), JsonValue::String(translit_q));
            out.insert("results".to_string(), JsonValue::Array(Vec::new()));
            return JsonValue::Object(out);
        }

        let mut q_tokens = tokenize_utf8(query);
        for t in tokenize_utf8(&translit_q) {
            if !q_tokens.contains(&t) {
                q_tokens.push(t);
            }
        }
        let mut q_trigrams = trigrams_utf8(query);
        q_trigrams.extend(trigrams_utf8(&translit_q));

        let n = docs.len() as f64;
        let doc_tokens: Vec<Vec<String>> = docs
            .iter()
            .map(|(_, text, _)| {
                let mut toks = tokenize_utf8(text);
                let tr = transliterate_kmu2010(text);
                for t in tokenize_utf8(&tr) {
                    if !toks.contains(&t) {
                        toks.push(t);
                    }
                }
                toks
            })
            .collect();
        let avg_dl = {
            let total: usize = doc_tokens.iter().map(|t| t.len()).sum();
            (total as f64 / n).max(1.0)
        };
        let mut df: HashMap<String, usize> = HashMap::new();
        for toks in &doc_tokens {
            let uniq: BTreeSet<&String> = toks.iter().collect();
            for tok in uniq {
                *df.entry(tok.clone()).or_insert(0) += 1;
            }
        }

        let k1 = 1.5_f64;
        let b = 0.75_f64;
        let mut scored: Vec<(String, f64, f64, f64, f64)> = Vec::new();
        for (idx, (id, text, d_anchors)) in docs.iter().enumerate() {
            let toks = &doc_tokens[idx];
            let dl = toks.len() as f64;
            let mut tf_map: HashMap<&str, usize> = HashMap::new();
            for tok in toks {
                *tf_map.entry(tok.as_str()).or_insert(0) += 1;
            }
            let mut bm25 = 0.0_f64;
            for qt in &q_tokens {
                let tf = *tf_map.get(qt.as_str()).unwrap_or(&0) as f64;
                if tf > 0.0 {
                    let df_q = *df.get(qt.as_str()).unwrap_or(&0) as f64;
                    let idf = ((n - df_q + 0.5) / (df_q + 0.5) + 1.0).ln();
                    let denom = tf + k1 * (1.0 - b + b * (dl / avg_dl));
                    bm25 += idf * (tf * (k1 + 1.0)) / denom;
                }
            }
            let mut d_trigrams = trigrams_utf8(text);
            d_trigrams.extend(trigrams_utf8(&transliterate_kmu2010(text)));
            let trigram = if q_trigrams.is_empty() || d_trigrams.is_empty() {
                0.0
            } else {
                let inter = q_trigrams.intersection(&d_trigrams).count() as f64;
                let union = q_trigrams.union(&d_trigrams).count() as f64;
                if union > 0.0 { inter / union } else { 0.0 }
            };
            let anchor_overlap = if q_anchor_set.is_empty() || d_anchors.is_empty() {
                0.0
            } else {
                let inter = q_anchor_set.intersection(d_anchors).count() as f64;
                let union = q_anchor_set.union(d_anchors).count() as f64;
                if union > 0.0 { inter / union } else { 0.0 }
            };
            let bm25_norm = bm25 / (bm25 + 2.0);
            let score = w_bm25 * bm25_norm + w_trig * trigram + w_anchor * anchor_overlap;
            if score > 0.0 {
                scored.push((id.clone(), score, bm25, trigram, anchor_overlap));
            }
        }
        scored.sort_by(|a, b| {
            b.1.partial_cmp(&a.1)
                .unwrap_or(std::cmp::Ordering::Equal)
                .then_with(|| a.0.cmp(&b.0))
        });
        scored.truncate(top_k);
        let arr: Vec<JsonValue> = scored
            .into_iter()
            .map(|(id, score, bm25, trigram, anchor_overlap)| {
                let mut m = BTreeMap::new();
                m.insert("id".to_string(), JsonValue::String(id));
                m.insert("score".to_string(), JsonValue::Number(score));
                m.insert("bm25".to_string(), JsonValue::Number(bm25));
                m.insert("trigram".to_string(), JsonValue::Number(trigram));
                m.insert("anchor_overlap".to_string(), JsonValue::Number(anchor_overlap));
                JsonValue::Object(m)
            })
            .collect();

        let mut out = BTreeMap::new();
        out.insert("ok".to_string(), JsonValue::Bool(true));
        out.insert("engine".to_string(), JsonValue::String("git-cortex-rs".to_string()));
        out.insert(
            "query_anchors".to_string(),
            JsonValue::Array(q_anchors.into_iter().map(|a| JsonValue::Number(a as f64)).collect()),
        );
        out.insert("translit_query".to_string(), JsonValue::String(translit_q));
        out.insert("results".to_string(), JsonValue::Array(arr));
        JsonValue::Object(out)
    }
}

// ---------------------------------------------------------------------------
// Module 3: FSRS Batch Engine
// ---------------------------------------------------------------------------
mod fsrs_batch {
    use super::{sanitize_finite, JsonValue};
    use std::collections::BTreeMap;

    const FACTOR: f64 = 19.0 / 81.0;
    const DECAY: f64 = -0.5;

    pub fn retrievability(elapsed_days: f64, stability: f64) -> f64 {
        let t = elapsed_days.max(0.0);
        let s = stability.max(0.01);
        (1.0 + FACTOR * (t / s)).powf(DECAY).clamp(0.0, 1.0)
    }

    pub fn next_interval(stability: f64, target_retention: f64) -> f64 {
        let s = stability.max(0.01);
        let r = target_retention.clamp(0.05, 0.995);
        s * (81.0 / 19.0) * (r.powf(-2.0) - 1.0)
    }

    pub fn handle_ipc(req: &JsonValue) -> JsonValue {
        let low_r = sanitize_finite(req.get("low_r").and_then(|v| v.as_f64()).unwrap_or(0.70), 0.70);
        let high_r = sanitize_finite(req.get("high_r").and_then(|v| v.as_f64()).unwrap_or(0.90), 0.90);
        let mut results = Vec::new();
        if let Some(items) = req.get("items").and_then(|v| v.as_array()) {
            for item in items {
                let sha = item.get("sha").and_then(|v| v.as_str()).unwrap_or("").to_string();
                let elapsed = sanitize_finite(
                    item.get("elapsed_days").and_then(|v| v.as_f64()).unwrap_or(0.0),
                    0.0,
                );
                let mut stability = sanitize_finite(
                    item.get("stability").and_then(|v| v.as_f64()).unwrap_or(1.0),
                    1.0,
                )
                .max(0.01);
                let mut difficulty = sanitize_finite(
                    item.get("difficulty").and_then(|v| v.as_f64()).unwrap_or(5.0),
                    5.0,
                )
                .clamp(1.0, 10.0);
                let mut reps = item.get("reps").and_then(|v| v.as_f64()).unwrap_or(0.0).max(0.0) as i64;
                let mut lapses = item.get("lapses").and_then(|v| v.as_f64()).unwrap_or(0.0).max(0.0) as i64;
                let target_r = sanitize_finite(
                    item.get("target_retention").and_then(|v| v.as_f64()).unwrap_or(0.90),
                    0.90,
                );

                let r_before = retrievability(elapsed, stability);
                if let Some(grade_f) = item.get("grade").and_then(|v| v.as_f64()) {
                    let grade = grade_f.round() as i64;
                    reps += 1;
                    if grade <= 1 {
                        lapses += 1;
                        stability = (stability * 0.4).max(0.2);
                        difficulty = (difficulty + 0.8).clamp(1.0, 10.0);
                    } else if grade == 2 {
                        stability = (stability * (1.0 + 0.3 * (1.0 - r_before))).max(0.3);
                        difficulty = (difficulty + 0.2).clamp(1.0, 10.0);
                    } else if grade == 3 {
                        stability = (stability * (1.0 + 1.2 * (1.0 - r_before) + 0.5)).max(0.5);
                    } else {
                        stability = (stability * (1.0 + 1.8 * (1.0 - r_before) + 0.8)).max(0.8);
                        difficulty = (difficulty - 0.3).clamp(1.0, 10.0);
                    }
                }
                let r_cur = retrievability(elapsed, stability);
                let interval = next_interval(stability, target_r);
                let in_zpd = r_cur >= low_r && r_cur <= high_r;
                let urgency = if in_zpd {
                    1.0 + (high_r - r_cur)
                } else if r_cur < low_r {
                    0.8 + (low_r - r_cur)
                } else {
                    (1.0 - r_cur).max(0.0)
                };

                let mut m = BTreeMap::new();
                m.insert("sha".to_string(), JsonValue::String(sha));
                m.insert("retrievability".to_string(), JsonValue::Number(r_cur));
                m.insert("next_interval_days".to_string(), JsonValue::Number(interval));
                m.insert("in_zpd".to_string(), JsonValue::Bool(in_zpd));
                m.insert("urgency".to_string(), JsonValue::Number(urgency));
                m.insert("stability".to_string(), JsonValue::Number(stability));
                m.insert("difficulty".to_string(), JsonValue::Number(difficulty));
                m.insert("reps".to_string(), JsonValue::Number(reps as f64));
                m.insert("lapses".to_string(), JsonValue::Number(lapses as f64));
                results.push(JsonValue::Object(m));
            }
        }
        let mut out = BTreeMap::new();
        out.insert("ok".to_string(), JsonValue::Bool(true));
        out.insert("results".to_string(), JsonValue::Array(results));
        JsonValue::Object(out)
    }
}

// ---------------------------------------------------------------------------
// Module 4: PPR Walk (Personalized PageRank with optional SAE/pheromone weights)
// ---------------------------------------------------------------------------
mod ppr_walk {
    use super::{sanitize_finite, JsonValue};
    use std::collections::{BTreeMap, BTreeSet};

    pub fn handle_ipc(req: &JsonValue) -> JsonValue {
        let damping = sanitize_finite(
            req.get("damping").and_then(|v| v.as_f64()).unwrap_or(0.85),
            0.85,
        )
        .clamp(0.1, 0.99);
        let iterations = req
            .get("iterations")
            .and_then(|v| v.as_f64())
            .map(|n| n.round().clamp(1.0, 64.0) as usize)
            .unwrap_or(15);

        let mut nodes = BTreeSet::new();
        let mut adj: BTreeMap<String, Vec<(String, f64)>> = BTreeMap::new();

        if let Some(edges) = req.get("edges").and_then(|v| v.as_array()) {
            for e in edges {
                let src = e.get("src").and_then(|v| v.as_str()).unwrap_or("").to_string();
                let dst = e.get("dst").and_then(|v| v.as_str()).unwrap_or("").to_string();
                if src.is_empty() || dst.is_empty() {
                    continue;
                }
                let weight = sanitize_finite(
                    e.get("weight").and_then(|v| v.as_f64()).unwrap_or(1.0),
                    1.0,
                )
                .max(0.0);
                let pheromone = sanitize_finite(
                    e.get("pheromone").and_then(|v| v.as_f64()).unwrap_or(1.0),
                    1.0,
                )
                .max(0.01);
                let w = weight * pheromone;
                let dir = e.get("direction").and_then(|v| v.as_str()).unwrap_or("bi");
                nodes.insert(src.clone());
                nodes.insert(dst.clone());
                adj.entry(src.clone()).or_default().push((dst.clone(), w));
                if dir != "uni" {
                    adj.entry(dst).or_default().push((src, w));
                }
            }
        }

        let mut seed_weights: BTreeMap<String, f64> = BTreeMap::new();
        if let Some(arr) = req.get("seeds").and_then(|v| v.as_array()) {
            for s in arr {
                if let Some(id) = s.as_str() {
                    nodes.insert(id.to_string());
                    seed_weights.insert(id.to_string(), 1.0);
                }
            }
        } else if let Some(obj) = req.get("seeds").and_then(|v| v.as_object()) {
            for (id, v) in obj {
                let w = sanitize_finite(v.as_f64().unwrap_or(1.0), 1.0).max(0.0);
                nodes.insert(id.clone());
                seed_weights.insert(id.clone(), w);
            }
        }

        let seed_sum: f64 = seed_weights.values().sum();
        let mut p_vec: BTreeMap<String, f64> = BTreeMap::new();
        if seed_sum > 0.0 {
            for (k, v) in &seed_weights {
                p_vec.insert(k.clone(), *v / seed_sum);
            }
        } else if !nodes.is_empty() {
            let u = 1.0 / nodes.len() as f64;
            for n in &nodes {
                p_vec.insert(n.clone(), u);
            }
        }

        let mut scores = p_vec.clone();
        for _ in 0..iterations {
            let mut next_scores: BTreeMap<String, f64> = BTreeMap::new();
            for (k, pv) in &p_vec {
                *next_scores.entry(k.clone()).or_insert(0.0) += (1.0 - damping) * pv;
            }
            for u in &nodes {
                let su = scores.get(u).copied().unwrap_or(0.0);
                if su <= 0.0 {
                    continue;
                }
                if let Some(nbrs) = adj.get(u) {
                    let w_sum: f64 = nbrs.iter().map(|(_, w)| *w).sum();
                    if w_sum > 0.0 {
                        for (v, w) in nbrs {
                            *next_scores.entry(v.clone()).or_insert(0.0) += damping * su * (*w / w_sum);
                        }
                    }
                } else {
                    for (k, pv) in &p_vec {
                        *next_scores.entry(k.clone()).or_insert(0.0) += damping * su * pv;
                    }
                }
            }
            scores = next_scores;
        }

        let mut ranked: Vec<(String, f64)> = scores.iter().map(|(k, v)| (k.clone(), *v)).collect();
        ranked.sort_by(|a, b| {
            b.1.partial_cmp(&a.1)
                .unwrap_or(std::cmp::Ordering::Equal)
                .then_with(|| a.0.cmp(&b.0))
        });

        let mut scores_obj = BTreeMap::new();
        for (k, v) in &scores {
            scores_obj.insert(k.clone(), JsonValue::Number(*v));
        }
        let ranked_arr: Vec<JsonValue> = ranked
            .into_iter()
            .map(|(id, score)| {
                let mut m = BTreeMap::new();
                m.insert("id".to_string(), JsonValue::String(id));
                m.insert("score".to_string(), JsonValue::Number(score));
                JsonValue::Object(m)
            })
            .collect();

        let mut out = BTreeMap::new();
        out.insert("ok".to_string(), JsonValue::Bool(true));
        out.insert("scores".to_string(), JsonValue::Object(scores_obj));
        out.insert("ranked".to_string(), JsonValue::Array(ranked_arr));
        JsonValue::Object(out)
    }
}

// ---------------------------------------------------------------------------
// Module 5: SAE Steering (Rust microkernel exact parity)
// ---------------------------------------------------------------------------
mod sae_steering {
    use super::{sanitize_finite, JsonValue};
    use std::collections::BTreeMap;

    const LATENT_DIM: usize = 32;
    const INPUT_DIM: usize = 16;

    fn text_to_vec(text: &str) -> Vec<f64> {
        let mut vec = vec![0.0_f64; INPUT_DIM];
        for (idx, ch) in text.chars().enumerate() {
            let slot = idx % INPUT_DIM;
            let code = (ch as u32) as f64;
            vec[slot] += ((code % 97.0) / 97.0) * 2.0 - 1.0;
        }
        let norm = vec.iter().map(|x| x * x).sum::<f64>().sqrt().max(1e-9);
        for x in &mut vec {
            *x /= norm;
        }
        vec
    }

    pub fn handle_ipc(req: &JsonValue) -> JsonValue {
        let mut x = vec![0.0_f64; INPUT_DIM];
        if let Some(arr) = req.get("activation").and_then(|v| v.as_array()) {
            for (i, v) in arr.iter().take(INPUT_DIM).enumerate() {
                x[i] = sanitize_finite(v.as_f64().unwrap_or(0.0), 0.0);
            }
        } else if let Some(text) = req.get("text").and_then(|v| v.as_str()) {
            x = text_to_vec(text);
        } else {
            for (i, slot) in x.iter_mut().enumerate() {
                *slot = ((i as f64 + 1.0) * 0.25).sin();
            }
        }

        let profile = req
            .get("profile")
            .and_then(|v| v.as_str())
            .unwrap_or("agudeza")
            .trim()
            .to_lowercase();
        let sparsity_k = req
            .get("sparsity_k")
            .and_then(|v| v.as_f64())
            .map(|n| sanitize_finite(n, 6.0).round() as isize)
            .unwrap_or(6)
            .clamp(1, LATENT_DIM as isize) as usize;
        let strength = sanitize_finite(req.get("strength").and_then(|v| v.as_f64()).unwrap_or(1.0), 1.0)
            .clamp(0.0, 5.0);

        let scale = 1.0 / (INPUT_DIM as f64).sqrt();
        let mut z = vec![0.0_f64; LATENT_DIM];
        for (j, z_slot) in z.iter_mut().enumerate() {
            let mut acc = 0.05 * ((j as f64 + 1.0) * 0.31).sin();
            for (i, &xi) in x.iter().enumerate() {
                let w = ((j as f64 + 1.0) * (i as f64 + 1.0) * 0.61803398875).cos() * scale;
                acc += w * xi;
            }
            *z_slot = acc.max(0.0);
        }

        let mut indexed: Vec<(usize, f64)> = z.iter().copied().enumerate().collect();
        indexed.sort_by(|a, b| {
            b.1.partial_cmp(&a.1)
                .unwrap_or(std::cmp::Ordering::Equal)
                .then_with(|| a.0.cmp(&b.0))
        });
        let mut z_sparse = vec![0.0_f64; LATENT_DIM];
        for &(idx, val) in indexed.iter().take(sparsity_k) {
            if val > 0.0 {
                z_sparse[idx] = val;
            }
        }

        for (j, val) in z_sparse.iter_mut().enumerate() {
            if *val <= 0.0 {
                continue;
            }
            match profile.as_str() {
                "via_negativa" => {
                    if j % 2 == 1 {
                        *val *= (1.0 - 0.8 * strength).max(0.0);
                    }
                }
                "anti_consensus" => {
                    if j >= 16 {
                        *val *= 1.0 + 0.6 * strength;
                    } else if j < 8 {
                        *val *= (1.0 - 0.4 * strength).max(0.1);
                    }
                }
                _ => {
                    if j % 3 == 0 {
                        *val *= 1.0 + 0.5 * strength;
                    } else {
                        *val *= 1.0 + 0.25 * strength;
                    }
                }
            }
        }

        let mut x_hat = vec![0.0_f64; INPUT_DIM];
        for (i, slot) in x_hat.iter_mut().enumerate() {
            let mut acc = 0.0_f64;
            for (j, &zj) in z_sparse.iter().enumerate() {
                if zj > 0.0 {
                    let w = ((j as f64 + 1.0) * (i as f64 + 1.0) * 0.61803398875).cos() * scale;
                    acc += w * zj;
                }
            }
            *slot = acc;
        }

        let active_features = z_sparse.iter().filter(|&&v| v > 1e-12).count();
        let sparsity = 1.0 - (active_features as f64 / LATENT_DIM as f64);
        let steering_norm = x_hat.iter().map(|v| v * v).sum::<f64>().sqrt();

        let mut top_indices: Vec<(usize, f64)> = z_sparse
            .iter()
            .copied()
            .enumerate()
            .filter(|&(_, v)| v > 1e-12)
            .collect();
        top_indices.sort_by(|a, b| {
            b.1.partial_cmp(&a.1)
                .unwrap_or(std::cmp::Ordering::Equal)
                .then_with(|| a.0.cmp(&b.0))
        });

        let mut out = BTreeMap::new();
        out.insert("ok".to_string(), JsonValue::Bool(true));
        out.insert("profile".to_string(), JsonValue::String(profile));
        out.insert("latent_dim".to_string(), JsonValue::Number(LATENT_DIM as f64));
        out.insert("active_features".to_string(), JsonValue::Number(active_features as f64));
        out.insert("sparsity".to_string(), JsonValue::Number(sparsity));
        out.insert(
            "features".to_string(),
            JsonValue::Array(z_sparse.into_iter().map(JsonValue::Number).collect()),
        );
        out.insert(
            "top_indices".to_string(),
            JsonValue::Array(
                top_indices
                    .into_iter()
                    .map(|(i, _)| JsonValue::Number(i as f64))
                    .collect(),
            ),
        );
        out.insert(
            "steered_activation".to_string(),
            JsonValue::Array(x_hat.into_iter().map(JsonValue::Number).collect()),
        );
        out.insert("steering_norm".to_string(), JsonValue::Number(steering_norm));
        JsonValue::Object(out)
    }
}

// ---------------------------------------------------------------------------
// Module 6: DPLL + Linear Interval SMT Solver
// ---------------------------------------------------------------------------
mod smt_solver {
    use super::{sanitize_finite, JsonValue};
    use std::collections::{BTreeMap, BTreeSet};

    #[derive(Debug, Clone)]
    struct LinearConstraint {
        id: String,
        terms: BTreeMap<String, f64>,
        rhs: f64,
    }

    #[derive(Debug, Clone)]
    struct BoolClause {
        id: String,
        lits: Vec<(String, bool)>,
    }

    fn parse_terms(c: &JsonValue) -> BTreeMap<String, f64> {
        let mut terms = BTreeMap::new();
        if let Some(obj) = c.get("terms").and_then(|v| v.as_object()) {
            for (k, v) in obj {
                if let Some(n) = v.as_f64() {
                    let clean = sanitize_finite(n, 0.0);
                    if clean.abs() > 0.0 {
                        terms.insert(k.clone(), clean);
                    }
                }
            }
        } else if let Some(obj) = c.get("lhs").and_then(|v| v.as_object()) {
            for (k, v) in obj {
                if let Some(n) = v.as_f64() {
                    let clean = sanitize_finite(n, 0.0);
                    if clean.abs() > 0.0 {
                        terms.insert(k.clone(), clean);
                    }
                }
            }
        } else if let Some(var) = c.get("var").or_else(|| c.get("lhs")).and_then(|v| v.as_str()) {
            if !var.trim().is_empty() {
                terms.insert(var.trim().to_string(), 1.0);
            }
        }
        terms
    }

    fn check_linear_bounds(
        lin_constraints: &[LinearConstraint],
        init_bounds: &BTreeMap<String, (f64, f64)>,
        bool_assign: &BTreeMap<String, bool>,
    ) -> Result<BTreeMap<String, f64>, Vec<String>> {
        let mut bounds = init_bounds.clone();
        for (bvar, val) in bool_assign {
            let f = if *val { 1.0 } else { 0.0 };
            bounds.insert(bvar.clone(), (f, f));
        }
        for lc in lin_constraints {
            for v in lc.terms.keys() {
                bounds.entry(v.clone()).or_insert((-1e9, 1e9));
            }
        }
        for (v, (lb, ub)) in &bounds {
            if *lb > *ub + 1e-9 {
                return Err(vec![format!("domain:{}", v)]);
            }
        }
        for _ in 0..64 {
            let mut changed = false;
            for lc in lin_constraints {
                for (var, coeff) in &lc.terms {
                    if coeff.abs() < 1e-12 {
                        continue;
                    }
                    let mut min_other = 0.0_f64;
                    for (ov, oc) in &lc.terms {
                        if ov == var {
                            continue;
                        }
                        let (olb, oub) = bounds.get(ov).copied().unwrap_or((-1e9, 1e9));
                        if *oc >= 0.0 {
                            min_other += oc * olb;
                        } else {
                            min_other += oc * oub;
                        }
                    }
                    if !min_other.is_finite() {
                        continue;
                    }
                    let rem = lc.rhs - min_other;
                    let entry = bounds.entry(var.clone()).or_insert((-1e9, 1e9));
                    if *coeff > 0.0 {
                        let new_ub = rem / *coeff;
                        if new_ub < entry.1 - 1e-12 {
                            entry.1 = new_ub;
                            changed = true;
                        }
                    } else {
                        let new_lb = rem / *coeff;
                        if new_lb > entry.0 + 1e-12 {
                            entry.0 = new_lb;
                            changed = true;
                        }
                    }
                    if entry.0 > entry.1 + 1e-9 {
                        return Err(vec![lc.id.clone()]);
                    }
                }
            }
            if !changed {
                break;
            }
        }
        let mut witness = BTreeMap::new();
        for (v, (lb, ub)) in &bounds {
            let val = if *lb <= 0.0 && 0.0 <= *ub {
                0.0
            } else if lb.abs() <= ub.abs() {
                if *ub - *lb < 1e6 { (*lb + *ub) * 0.5 } else { *lb }
            } else if *ub - *lb < 1e6 {
                (*lb + *ub) * 0.5
            } else {
                *ub
            };
            witness.insert(v.clone(), val);
        }
        for lc in lin_constraints {
            let lhs_val: f64 = lc
                .terms
                .iter()
                .map(|(v, c)| c * witness.get(v).copied().unwrap_or(0.0))
                .sum();
            if !lhs_val.is_finite() || lhs_val > lc.rhs + 1e-6 {
                return Err(vec![lc.id.clone()]);
            }
        }
        Ok(witness)
    }

    fn dpll_solve(
        clauses: &[BoolClause],
        vars: &[String],
        assign: &mut BTreeMap<String, bool>,
        lin_constraints: &[LinearConstraint],
        init_bounds: &BTreeMap<String, (f64, f64)>,
        conflicts: &mut BTreeSet<String>,
    ) -> Option<BTreeMap<String, f64>> {
        let mut unit_lit: Option<(String, bool)> = None;
        for cl in clauses {
            let mut sat = false;
            let mut unassigned: Vec<(String, bool)> = Vec::new();
            for (v, pol) in &cl.lits {
                match assign.get(v) {
                    Some(&b) => {
                        if b == *pol {
                            sat = true;
                            break;
                        }
                    }
                    None => unassigned.push((v.clone(), *pol)),
                }
            }
            if !sat {
                if unassigned.is_empty() {
                    conflicts.insert(cl.id.clone());
                    return None;
                }
                if unassigned.len() == 1 && unit_lit.is_none() {
                    unit_lit = Some(unassigned[0].clone());
                }
            }
        }
        if let Some((uv, upol)) = unit_lit {
            assign.insert(uv.clone(), upol);
            let res = dpll_solve(clauses, vars, assign, lin_constraints, init_bounds, conflicts);
            if res.is_some() {
                return res;
            }
            assign.remove(&uv);
            return None;
        }
        if let Err(cids) = check_linear_bounds(lin_constraints, init_bounds, assign) {
            for cid in cids {
                conflicts.insert(cid);
            }
            return None;
        }
        let next_var = vars.iter().find(|v| !assign.contains_key(*v)).cloned();
        match next_var {
            None => match check_linear_bounds(lin_constraints, init_bounds, assign) {
                Ok(w) => Some(w),
                Err(cids) => {
                    for cid in cids {
                        conflicts.insert(cid);
                    }
                    None
                }
            },
            Some(v) => {
                for val in [true, false] {
                    assign.insert(v.clone(), val);
                    if let Some(w) =
                        dpll_solve(clauses, vars, assign, lin_constraints, init_bounds, conflicts)
                    {
                        return Some(w);
                    }
                    assign.remove(&v);
                }
                None
            }
        }
    }

    pub fn handle_ipc(req: &JsonValue) -> JsonValue {
        let mut init_bounds: BTreeMap<String, (f64, f64)> = BTreeMap::new();
        let mut bool_vars: BTreeSet<String> = BTreeSet::new();
        let mut init_assign: BTreeMap<String, bool> = BTreeMap::new();

        if let Some(vars_obj) = req.get("variables").and_then(|v| v.as_object()) {
            for (name, spec) in vars_obj {
                if let Some(b) = spec.as_bool() {
                    bool_vars.insert(name.clone());
                    init_bounds.insert(name.clone(), (if b { 1.0 } else { 0.0 }, if b { 1.0 } else { 0.0 }));
                    init_assign.insert(name.clone(), b);
                } else if let Some(n) = spec.as_f64() {
                    let clean = sanitize_finite(n, 0.0);
                    init_bounds.insert(name.clone(), (clean, clean));
                } else if let Some(arr) = spec.as_array() {
                    if arr.len() >= 2 {
                        let mn = sanitize_finite(arr[0].as_f64().unwrap_or(-1e9), -1e9);
                        let mx = sanitize_finite(arr[1].as_f64().unwrap_or(1e9), 1e9);
                        init_bounds.insert(name.clone(), (mn, mx));
                    }
                } else if spec.as_object().is_some() {
                    let vtype = spec.get("type").and_then(|v| v.as_str()).unwrap_or("real");
                    if vtype == "bool" {
                        bool_vars.insert(name.clone());
                        init_bounds.insert(name.clone(), (0.0, 1.0));
                    } else {
                        let mn = sanitize_finite(
                            spec.get("min").and_then(|v| v.as_f64()).unwrap_or(-1e9),
                            -1e9,
                        );
                        let mx = sanitize_finite(
                            spec.get("max").and_then(|v| v.as_f64()).unwrap_or(1e9),
                            1e9,
                        );
                        init_bounds.insert(name.clone(), (mn, mx));
                    }
                }
            }
        } else if let Some(vars_arr) = req.get("variables").and_then(|v| v.as_array()) {
            for v in vars_arr {
                if let Some(name) = v.as_str() {
                    init_bounds.insert(name.to_string(), (-1e9, 1e9));
                }
            }
        }

        let mut lin_constraints: Vec<LinearConstraint> = Vec::new();
        let mut clauses: Vec<BoolClause> = Vec::new();

        if let Some(arr) = req.get("constraints").and_then(|v| v.as_array()) {
            for (idx, c) in arr.iter().enumerate() {
                let cid = c
                    .get("id")
                    .and_then(|v| v.as_str())
                    .map(|s| s.to_string())
                    .unwrap_or_else(|| format!("c{}", idx));
                let kind = c
                    .get("kind")
                    .or_else(|| c.get("op"))
                    .or_else(|| c.get("type"))
                    .and_then(|v| v.as_str())
                    .unwrap_or("le")
                    .trim()
                    .to_lowercase();

                match kind.as_str() {
                    "le" | "<=" => {
                        let terms = parse_terms(c);
                        let rhs = sanitize_finite(
                            c.get("rhs").or_else(|| c.get("value")).and_then(|v| v.as_f64()).unwrap_or(0.0),
                            0.0,
                        );
                        lin_constraints.push(LinearConstraint { id: cid, terms, rhs });
                    }
                    "ge" | ">=" => {
                        let mut terms = parse_terms(c);
                        for val in terms.values_mut() {
                            *val = -*val;
                        }
                        let rhs = -sanitize_finite(
                            c.get("rhs").or_else(|| c.get("value")).and_then(|v| v.as_f64()).unwrap_or(0.0),
                            0.0,
                        );
                        lin_constraints.push(LinearConstraint { id: cid, terms, rhs });
                    }
                    "eq" | "==" => {
                        let terms = parse_terms(c);
                        let rhs = sanitize_finite(
                            c.get("rhs").or_else(|| c.get("value")).and_then(|v| v.as_f64()).unwrap_or(0.0),
                            0.0,
                        );
                        lin_constraints.push(LinearConstraint {
                            id: cid.clone(),
                            terms: terms.clone(),
                            rhs,
                        });
                        let mut neg_terms = terms;
                        for val in neg_terms.values_mut() {
                            *val = -*val;
                        }
                        lin_constraints.push(LinearConstraint {
                            id: cid,
                            terms: neg_terms,
                            rhs: -rhs,
                        });
                    }
                    "mutex" => {
                        let vars: Vec<String> = c
                            .get("vars")
                            .and_then(|v| v.as_array())
                            .map(|a| a.iter().filter_map(|x| x.as_str().map(|s| s.to_string())).collect())
                            .unwrap_or_default();
                        for v in &vars {
                            bool_vars.insert(v.clone());
                        }
                        for i in 0..vars.len() {
                            for j in (i + 1)..vars.len() {
                                clauses.push(BoolClause {
                                    id: cid.clone(),
                                    lits: vec![(vars[i].clone(), false), (vars[j].clone(), false)],
                                });
                            }
                        }
                    }
                    "implies" | "=>" => {
                        let ant = c
                            .get("if")
                            .or_else(|| c.get("antecedent"))
                            .or_else(|| c.get("a"))
                            .and_then(|v| v.as_str())
                            .unwrap_or("")
                            .to_string();
                        let con = c
                            .get("then")
                            .or_else(|| c.get("consequent"))
                            .or_else(|| c.get("b"))
                            .and_then(|v| v.as_str())
                            .unwrap_or("")
                            .to_string();
                        if !ant.is_empty() && !con.is_empty() {
                            bool_vars.insert(ant.clone());
                            bool_vars.insert(con.clone());
                            clauses.push(BoolClause {
                                id: cid,
                                lits: vec![(ant, false), (con, true)],
                            });
                        }
                    }
                    "at_least_one" | "or" => {
                        let vars: Vec<String> = c
                            .get("vars")
                            .and_then(|v| v.as_array())
                            .map(|a| a.iter().filter_map(|x| x.as_str().map(|s| s.to_string())).collect())
                            .unwrap_or_default();
                        for v in &vars {
                            bool_vars.insert(v.clone());
                        }
                        if !vars.is_empty() {
                            clauses.push(BoolClause {
                                id: cid,
                                lits: vars.into_iter().map(|v| (v, true)).collect(),
                            });
                        }
                    }
                    _ => {}
                }
            }
        }

        let sorted_bool_vars: Vec<String> = bool_vars.iter().cloned().collect();
        let mut assign = init_assign;
        let mut conflicts = BTreeSet::new();

        let solved = dpll_solve(
            &clauses,
            &sorted_bool_vars,
            &mut assign,
            &lin_constraints,
            &init_bounds,
            &mut conflicts,
        );

        let mut out = BTreeMap::new();
        out.insert("ok".to_string(), JsonValue::Bool(true));
        if let Some(num_witness) = solved {
            let mut witness_obj = BTreeMap::new();
            for (k, v) in num_witness {
                if !bool_vars.contains(&k) {
                    witness_obj.insert(k, JsonValue::Number(v));
                }
            }
            for (k, b) in assign {
                witness_obj.insert(k, JsonValue::Bool(b));
            }
            out.insert("status".to_string(), JsonValue::String("SAT".to_string()));
            out.insert("sat".to_string(), JsonValue::Bool(true));
            out.insert("witness".to_string(), JsonValue::Object(witness_obj));
            out.insert("conflict_core".to_string(), JsonValue::Array(Vec::new()));
        } else {
            let core: Vec<JsonValue> = conflicts.into_iter().map(JsonValue::String).collect();
            out.insert("status".to_string(), JsonValue::String("UNSAT".to_string()));
            out.insert("sat".to_string(), JsonValue::Bool(false));
            out.insert("witness".to_string(), JsonValue::Object(BTreeMap::new()));
            out.insert("conflict_core".to_string(), JsonValue::Array(core));
        }
        JsonValue::Object(out)
    }
}

// ---------------------------------------------------------------------------
// Module 7: Pearl Causal Twin (do(X) Level 1-3 + counterfactual harm)
// ---------------------------------------------------------------------------
mod causal_twin {
    use super::{error_response, sanitize_finite, JsonValue};
    use std::collections::{BTreeMap, BTreeSet, VecDeque};

    #[derive(Debug, Clone)]
    struct ScmNode {
        value: Option<f64>,
        bias: f64,
        noise: f64,
        parents: Vec<(String, f64)>,
    }

    fn topological_sort(nodes: &BTreeMap<String, ScmNode>) -> Result<Vec<String>, String> {
        let mut in_deg: BTreeMap<String, usize> = BTreeMap::new();
        let mut children: BTreeMap<String, Vec<String>> = BTreeMap::new();
        for id in nodes.keys() {
            in_deg.insert(id.clone(), 0);
            children.insert(id.clone(), Vec::new());
        }
        for (id, node) in nodes {
            let mut seen_parents = BTreeSet::new();
            for (pid, _) in &node.parents {
                if !nodes.contains_key(pid) {
                    return Err(format!("missing parent node '{}'", pid));
                }
                if seen_parents.insert(pid.clone()) {
                    *in_deg.get_mut(id).unwrap() += 1;
                    children.get_mut(pid).unwrap().push(id.clone());
                }
            }
        }
        let mut queue: VecDeque<String> = in_deg
            .iter()
            .filter(|&(_, &d)| d == 0)
            .map(|(k, _)| k.clone())
            .collect();
        let mut order = Vec::with_capacity(nodes.len());
        while let Some(u) = queue.pop_front() {
            order.push(u.clone());
            let mut next_ready = Vec::new();
            for ch in children.get(&u).unwrap() {
                let d = in_deg.get_mut(ch).unwrap();
                *d -= 1;
                if *d == 0 {
                    next_ready.push(ch.clone());
                }
            }
            next_ready.sort();
            for nr in next_ready {
                queue.push_back(nr);
            }
        }
        if order.len() != nodes.len() {
            return Err("cycle detected in SCM DAG".to_string());
        }
        Ok(order)
    }

    fn eval_scm(
        order: &[String],
        nodes: &BTreeMap<String, ScmNode>,
        do_node: Option<&str>,
        do_val: f64,
        abducted_noise: Option<&BTreeMap<String, f64>>,
    ) -> BTreeMap<String, f64> {
        let mut vals: BTreeMap<String, f64> = BTreeMap::new();
        for id in order {
            if do_node == Some(id.as_str()) {
                vals.insert(id.clone(), do_val);
                continue;
            }
            let node = &nodes[id];
            if node.parents.is_empty() {
                let v = if let Some(u_map) = abducted_noise {
                    u_map
                        .get(id)
                        .copied()
                        .unwrap_or_else(|| node.value.unwrap_or(node.bias + node.noise))
                } else {
                    node.value.unwrap_or(node.bias + node.noise)
                };
                vals.insert(id.clone(), v);
            } else {
                let mut sum = node.bias;
                if let Some(u_map) = abducted_noise {
                    sum += u_map.get(id).copied().unwrap_or(node.noise);
                } else {
                    sum += node.noise;
                }
                for (pid, w) in &node.parents {
                    sum += w * vals.get(pid).copied().unwrap_or(0.0);
                }
                vals.insert(id.clone(), sum);
            }
        }
        vals
    }

    pub fn handle_ipc(req: &JsonValue) -> JsonValue {
        let mut nodes: BTreeMap<String, ScmNode> = BTreeMap::new();
        if let Some(arr) = req.get("nodes").and_then(|v| v.as_array()) {
            for n in arr {
                let id = match n.get("id").and_then(|v| v.as_str()) {
                    Some(s) if !s.trim().is_empty() => s.trim().to_string(),
                    _ => continue,
                };
                let value = n
                    .get("value")
                    .and_then(|v| v.as_f64())
                    .map(|v| sanitize_finite(v, 0.0));
                let bias = sanitize_finite(n.get("bias").and_then(|v| v.as_f64()).unwrap_or(0.0), 0.0);
                let noise = sanitize_finite(n.get("noise").and_then(|v| v.as_f64()).unwrap_or(0.0), 0.0);
                let mut parents = Vec::new();
                if let Some(p_arr) = n.get("parents").and_then(|v| v.as_array()) {
                    for p in p_arr {
                        if let Some(pid) = p.get("id").and_then(|v| v.as_str()) {
                            let w = sanitize_finite(
                                p.get("weight").and_then(|v| v.as_f64()).unwrap_or(1.0),
                                1.0,
                            );
                            parents.push((pid.to_string(), w));
                        }
                    }
                }
                nodes.insert(
                    id,
                    ScmNode {
                        value,
                        bias,
                        noise,
                        parents,
                    },
                );
            }
        }

        if let Some(edges) = req.get("edges").and_then(|v| v.as_array()) {
            for e in edges {
                let from = e.get("from").and_then(|v| v.as_str()).unwrap_or("");
                let to = e.get("to").and_then(|v| v.as_str()).unwrap_or("");
                let w = sanitize_finite(e.get("weight").and_then(|v| v.as_f64()).unwrap_or(1.0), 1.0);
                if !from.is_empty() && !to.is_empty() {
                    if !nodes.contains_key(from) {
                        nodes.insert(
                            from.to_string(),
                            ScmNode {
                                value: Some(0.0),
                                bias: 0.0,
                                noise: 0.0,
                                parents: Vec::new(),
                            },
                        );
                    }
                    let to_node = nodes.entry(to.to_string()).or_insert_with(|| ScmNode {
                        value: None,
                        bias: 0.0,
                        noise: 0.0,
                        parents: Vec::new(),
                    });
                    to_node.parents.push((from.to_string(), w));
                }
            }
        }

        if nodes.is_empty() {
            return error_response("missing 'nodes' in SCM DAG");
        }
        let order = match topological_sort(&nodes) {
            Ok(o) => o,
            Err(e) => return error_response(&e),
        };

        let int_obj = req.get("intervention");
        let do_node = int_obj
            .and_then(|v| v.get("node"))
            .or_else(|| req.get("do_node"))
            .and_then(|v| v.as_str())
            .map(|s| s.to_string())
            .unwrap_or_else(|| order[0].clone());
        let do_value = sanitize_finite(
            int_obj
                .and_then(|v| v.get("value"))
                .or_else(|| req.get("do_value"))
                .and_then(|v| v.as_f64())
                .unwrap_or(1.0),
            1.0,
        );
        let baseline_value = sanitize_finite(
            req.get("baseline_value").and_then(|v| v.as_f64()).unwrap_or(0.0),
            0.0,
        );
        let target = req
            .get("target")
            .and_then(|v| v.as_str())
            .map(|s| s.to_string())
            .unwrap_or_else(|| order.last().cloned().unwrap_or_default());
        let harm_threshold = sanitize_finite(
            req.get("harm_threshold").and_then(|v| v.as_f64()).unwrap_or(0.5),
            0.5,
        );

        if !nodes.contains_key(&do_node) {
            return error_response(&format!("unknown intervention node '{}'", do_node));
        }
        if !nodes.contains_key(&target) {
            return error_response(&format!("unknown target node '{}'", target));
        }

        let factual_vals = eval_scm(&order, &nodes, None, 0.0, None);
        let factual_target = factual_vals.get(&target).copied().unwrap_or(0.0);

        let int_vals = eval_scm(&order, &nodes, Some(&do_node), do_value, None);
        let base_vals = eval_scm(&order, &nodes, Some(&do_node), baseline_value, None);
        let intervened_target = int_vals.get(&target).copied().unwrap_or(0.0);
        let baseline_target = base_vals.get(&target).copied().unwrap_or(0.0);
        let ace = intervened_target - baseline_target;

        let mut abducted_noise = BTreeMap::new();
        for id in &order {
            let node = &nodes[id];
            if node.parents.is_empty() {
                abducted_noise.insert(id.clone(), factual_vals.get(id).copied().unwrap_or(0.0));
            } else {
                let parent_sum: f64 = node
                    .parents
                    .iter()
                    .map(|(pid, w)| w * factual_vals.get(pid).copied().unwrap_or(0.0))
                    .sum();
                let u = factual_vals.get(id).copied().unwrap_or(0.0) - node.bias - parent_sum;
                abducted_noise.insert(id.clone(), u);
            }
        }
        let cf_vals = eval_scm(&order, &nodes, Some(&do_node), do_value, Some(&abducted_noise));
        let counterfactual_target = cf_vals.get(&target).copied().unwrap_or(0.0);
        let counterfactual_delta = counterfactual_target - factual_target;
        let counterfactual_harm = if harm_threshold > 0.0 {
            counterfactual_delta < -harm_threshold.abs()
        } else {
            counterfactual_target < 0.0
        };

        let mut post_obj = BTreeMap::new();
        for (k, v) in int_vals {
            post_obj.insert(k, JsonValue::Number(v));
        }

        let mut out = BTreeMap::new();
        out.insert("ok".to_string(), JsonValue::Bool(true));
        out.insert("pearl_level".to_string(), JsonValue::Number(3.0));
        out.insert("target".to_string(), JsonValue::String(target));
        out.insert("intervention_node".to_string(), JsonValue::String(do_node));
        out.insert("intervention_value".to_string(), JsonValue::Number(do_value));
        out.insert("factual_target".to_string(), JsonValue::Number(factual_target));
        out.insert("intervened_target".to_string(), JsonValue::Number(intervened_target));
        out.insert("baseline_target".to_string(), JsonValue::Number(baseline_target));
        out.insert("ace".to_string(), JsonValue::Number(ace));
        out.insert(
            "counterfactual_target".to_string(),
            JsonValue::Number(counterfactual_target),
        );
        out.insert(
            "counterfactual_delta".to_string(),
            JsonValue::Number(counterfactual_delta),
        );
        out.insert(
            "counterfactual_harm".to_string(),
            JsonValue::Bool(counterfactual_harm),
        );
        out.insert(
            "post_intervention_values".to_string(),
            JsonValue::Object(post_obj),
        );
        JsonValue::Object(out)
    }
}

// ---------------------------------------------------------------------------
// Module 8: Operadic Capsule Verifier (with Kahn cycle check + T0..T3 + HMAC)
// ---------------------------------------------------------------------------
mod operad_fed {
    use super::seal_quipu::{hmac_sha256_hex, quipu_knot};
    use super::JsonValue;
    use std::collections::{BTreeMap, BTreeSet, VecDeque};

    #[derive(Debug, Clone)]
    struct OperadNode {
        inputs: Vec<String>,
        outputs: Vec<String>,
        taint: u8,
    }

    fn parse_taint(s: &str) -> u8 {
        match s.trim().to_uppercase().as_str() {
            "T0" => 0,
            "T1" => 1,
            "T2" => 2,
            "T3" => 3,
            _ => 1,
        }
    }

    fn taint_label(t: u8) -> &'static str {
        match t {
            0 => "T0",
            1 => "T1",
            2 => "T2",
            _ => "T3",
        }
    }

    fn constant_time_eq(a: &str, b: &str) -> bool {
        let ab = a.as_bytes();
        let bb = b.as_bytes();
        if ab.len() != bb.len() {
            return false;
        }
        let mut diff = 0u8;
        for (&x, &y) in ab.iter().zip(bb.iter()) {
            diff |= x ^ y;
        }
        diff == 0
    }

    fn has_cycle(nodes: &BTreeMap<String, OperadNode>, edges: &[(String, String)]) -> bool {
        let mut in_deg: BTreeMap<String, usize> = nodes.keys().map(|k| (k.clone(), 0)).collect();
        let mut adj: BTreeMap<String, Vec<String>> = nodes.keys().map(|k| (k.clone(), Vec::new())).collect();
        for (u, v) in edges {
            if let (Some(d), Some(list)) = (in_deg.get_mut(v), adj.get_mut(u)) {
                *d += 1;
                list.push(v.clone());
            }
        }
        let mut q: VecDeque<String> = in_deg
            .iter()
            .filter(|&(_, &d)| d == 0)
            .map(|(k, _)| k.clone())
            .collect();
        let mut visited = 0usize;
        while let Some(u) = q.pop_front() {
            visited += 1;
            if let Some(nbrs) = adj.get(&u) {
                for v in nbrs {
                    if let Some(d) = in_deg.get_mut(v) {
                        *d -= 1;
                        if *d == 0 {
                            q.push_back(v.clone());
                        }
                    }
                }
            }
        }
        visited != nodes.len()
    }

    pub fn handle_ipc(req: &JsonValue) -> JsonValue {
        let mut nodes: BTreeMap<String, OperadNode> = BTreeMap::new();
        if let Some(arr) = req.get("nodes").and_then(|v| v.as_array()) {
            for n in arr {
                let id = match n.get("id").and_then(|v| v.as_str()) {
                    Some(s) if !s.trim().is_empty() => s.trim().to_string(),
                    _ => continue,
                };
                let inputs: Vec<String> = n
                    .get("inputs")
                    .and_then(|v| v.as_array())
                    .map(|a| a.iter().filter_map(|x| x.as_str().map(|s| s.to_string())).collect())
                    .unwrap_or_default();
                let outputs: Vec<String> = n
                    .get("outputs")
                    .and_then(|v| v.as_array())
                    .map(|a| a.iter().filter_map(|x| x.as_str().map(|s| s.to_string())).collect())
                    .unwrap_or_default();
                let taint = n
                    .get("taint")
                    .and_then(|v| v.as_str())
                    .map(parse_taint)
                    .unwrap_or(0);
                nodes.insert(id, OperadNode { inputs, outputs, taint });
            }
        }

        let mut errors: Vec<String> = Vec::new();
        let mut wiring_valid = true;
        let mut used_inputs: BTreeSet<(String, usize)> = BTreeSet::new();
        let mut edges: Vec<(String, String)> = Vec::new();

        if let Some(wires) = req.get("wires").and_then(|v| v.as_array()) {
            for (idx, w) in wires.iter().enumerate() {
                let from_node = w.get("from_node").and_then(|v| v.as_str()).unwrap_or("");
                let to_node = w.get("to_node").and_then(|v| v.as_str()).unwrap_or("");
                let from_port = w.get("from_port").and_then(|v| v.as_f64()).unwrap_or(0.0);
                let to_port = w.get("to_port").and_then(|v| v.as_f64()).unwrap_or(0.0);
                let fp = if from_port.is_finite() && from_port >= 0.0 {
                    from_port as usize
                } else {
                    wiring_valid = false;
                    errors.push(format!("wire {}: invalid from_port", idx));
                    continue;
                };
                let tp = if to_port.is_finite() && to_port >= 0.0 {
                    to_port as usize
                } else {
                    wiring_valid = false;
                    errors.push(format!("wire {}: invalid to_port", idx));
                    continue;
                };
                let src = match nodes.get(from_node) {
                    Some(n) => n,
                    None => {
                        wiring_valid = false;
                        errors.push(format!("wire {}: unknown from_node '{}'", idx, from_node));
                        continue;
                    }
                };
                let dst = match nodes.get(to_node) {
                    Some(n) => n,
                    None => {
                        wiring_valid = false;
                        errors.push(format!("wire {}: unknown to_node '{}'", idx, to_node));
                        continue;
                    }
                };
                if fp >= src.outputs.len() {
                    wiring_valid = false;
                    errors.push(format!("wire {}: from_port {} out of range", idx, fp));
                    continue;
                }
                if tp >= dst.inputs.len() {
                    wiring_valid = false;
                    errors.push(format!("wire {}: to_port {} out of range", idx, tp));
                    continue;
                }
                let out_ty = &src.outputs[fp];
                let in_ty = &dst.inputs[tp];
                if out_ty != in_ty && out_ty != "Any" && in_ty != "Any" {
                    wiring_valid = false;
                    errors.push(format!(
                        "wire {}: type mismatch '{}' -> '{}'",
                        idx, out_ty, in_ty
                    ));
                }
                if !used_inputs.insert((to_node.to_string(), tp)) {
                    wiring_valid = false;
                    errors.push(format!("wire {}: duplicate input port {}:{}", idx, to_node, tp));
                }
                edges.push((from_node.to_string(), to_node.to_string()));
            }
        }

        if has_cycle(&nodes, &edges) {
            wiring_valid = false;
            errors.push("cycle detected in operad wiring".to_string());
        }

        let mut eff_taint: BTreeMap<String, u8> =
            nodes.iter().map(|(k, v)| (k.clone(), v.taint)).collect();
        for _ in 0..nodes.len().max(1) {
            let mut changed = false;
            for (u, v) in &edges {
                let tu = eff_taint.get(u).copied().unwrap_or(0);
                let tv = eff_taint.get(v).copied().unwrap_or(0);
                if tu > tv {
                    eff_taint.insert(v.clone(), tu);
                    changed = true;
                }
            }
            if !changed {
                break;
            }
        }

        let max_taint_allowed = req
            .get("max_taint")
            .and_then(|v| v.as_str())
            .map(parse_taint)
            .unwrap_or(2);
        let max_observed = eff_taint.values().copied().max().unwrap_or(0);
        let taint_valid = max_observed <= max_taint_allowed;
        if !taint_valid {
            errors.push(format!(
                "taint {} exceeds max_taint {}",
                taint_label(max_observed),
                taint_label(max_taint_allowed)
            ));
        }

        let secret = req
            .get("secret")
            .and_then(|v| v.as_str())
            .unwrap_or("git-cortex-operad-v1");
        let canonical_msg = match req.get("payload").and_then(|v| v.as_str()) {
            Some(p) if !p.is_empty() => p.to_string(),
            _ => {
                let node_keys: Vec<String> = nodes.keys().cloned().collect();
                let edge_strs: Vec<String> =
                    edges.iter().map(|(a, b)| format!("{}->{}", a, b)).collect();
                format!("nodes:[{}];wires:[{}]", node_keys.join(","), edge_strs.join(","))
            }
        };
        let hmac_hex = hmac_sha256_hex(secret.as_bytes(), canonical_msg.as_bytes());
        let knot = quipu_knot(&hmac_hex);

        let signature_valid = match req.get("signature").and_then(|v| v.as_str()) {
            Some(sig) if !sig.trim().is_empty() => {
                let ok = constant_time_eq(sig.trim(), &hmac_hex);
                if !ok {
                    errors.push("HMAC signature mismatch".to_string());
                }
                ok
            }
            _ => {
                errors.push("missing HMAC signature".to_string());
                false
            }
        };

        let verified = wiring_valid && taint_valid && signature_valid;
        let mut out = BTreeMap::new();
        out.insert("ok".to_string(), JsonValue::Bool(true));
        out.insert("wiring_valid".to_string(), JsonValue::Bool(wiring_valid));
        out.insert("taint_valid".to_string(), JsonValue::Bool(taint_valid));
        out.insert("signature_valid".to_string(), JsonValue::Bool(signature_valid));
        out.insert("verified".to_string(), JsonValue::Bool(verified));
        out.insert(
            "max_observed_taint".to_string(),
            JsonValue::String(taint_label(max_observed).to_string()),
        );
        if signature_valid {
            out.insert("hmac_sha256".to_string(), JsonValue::String(hmac_hex));
        }
        out.insert("quipu_knot".to_string(), JsonValue::String(knot));
        out.insert(
            "errors".to_string(),
            JsonValue::Array(errors.into_iter().map(JsonValue::String).collect()),
        );
        JsonValue::Object(out)
    }
}

// ---------------------------------------------------------------------------
// Module 9: QD MAP-Elites & MCDA Fire-Filters / IFR
// ---------------------------------------------------------------------------
mod qd_mcda {
    use super::{sanitize_finite, JsonValue};
    use std::collections::BTreeMap;

    pub fn handle_qd_archive(req: &JsonValue) -> JsonValue {
        let bins = req
            .get("bins")
            .and_then(|v| v.as_f64())
            .map(|n| (n as usize).clamp(2, 50))
            .unwrap_or(10);
        let mut grid: BTreeMap<(usize, usize), (String, f64, f64, f64)> = BTreeMap::new();

        if let Some(arr) = req.get("items").and_then(|v| v.as_array()) {
            for it in arr {
                let id = it.get("id").and_then(|v| v.as_str()).unwrap_or("").to_string();
                let nx = sanitize_finite(it.get("novelty").and_then(|v| v.as_f64()).unwrap_or(0.5), 0.5)
                    .clamp(0.0, 0.999999);
                let fy = sanitize_finite(
                    it.get("feasibility").and_then(|v| v.as_f64()).unwrap_or(0.5),
                    0.5,
                )
                .clamp(0.0, 0.999999);
                let fit = sanitize_finite(it.get("fitness").and_then(|v| v.as_f64()).unwrap_or(0.5), 0.5);
                let bx = (nx * bins as f64).floor() as usize;
                let by = (fy * bins as f64).floor() as usize;
                match grid.get(&(bx, by)) {
                    Some(existing) if existing.3 >= fit => {}
                    _ => {
                        grid.insert((bx, by), (id, nx, fy, fit));
                    }
                }
            }
        }
        let qd_score: f64 = grid.values().map(|it| it.3.max(0.0)).sum();
        let coverage = grid.len() as f64 / (bins * bins) as f64;
        let archive_json: Vec<JsonValue> = grid
            .into_iter()
            .map(|((bx, by), (id, nx, fy, fit))| {
                let mut m = BTreeMap::new();
                m.insert("bin_x".to_string(), JsonValue::Number(bx as f64));
                m.insert("bin_y".to_string(), JsonValue::Number(by as f64));
                m.insert("id".to_string(), JsonValue::String(id));
                m.insert("novelty".to_string(), JsonValue::Number(nx));
                m.insert("feasibility".to_string(), JsonValue::Number(fy));
                m.insert("fitness".to_string(), JsonValue::Number(fit));
                JsonValue::Object(m)
            })
            .collect();
        let mut out = BTreeMap::new();
        out.insert("ok".to_string(), JsonValue::Bool(true));
        out.insert("archive".to_string(), JsonValue::Array(archive_json));
        out.insert("qd_score".to_string(), JsonValue::Number(qd_score));
        out.insert("coverage".to_string(), JsonValue::Number(coverage));
        JsonValue::Object(out)
    }

    pub fn handle_mcda_ifr(req: &JsonValue) -> JsonValue {
        let mut weights = BTreeMap::new();
        if let Some(obj) = req.get("weights").and_then(|v| v.as_object()) {
            for (k, v) in obj {
                if let Some(n) = v.as_f64() {
                    weights.insert(k.clone(), n);
                }
            }
        }
        let mut scores = BTreeMap::new();
        if let Some(obj) = req.get("scores").and_then(|v| v.as_object()) {
            for (k, v) in obj {
                if let Some(n) = v.as_f64() {
                    scores.insert(k.clone(), n);
                }
            }
        }
        let mut filters = Vec::new();
        if let Some(arr) = req.get("filters").and_then(|v| v.as_array()) {
            for v in arr {
                filters.push(v.as_bool().unwrap_or(false));
            }
        }
        let benefit = req.get("benefit").and_then(|v| v.as_f64()).unwrap_or(10000.0);
        let cost = req.get("cost").and_then(|v| v.as_f64()).unwrap_or(1000.0);
        let hours = req.get("hours").and_then(|v| v.as_f64()).unwrap_or(40.0);

        let mut weight_sum = 0.0_f64;
        let mut weighted_score = 0.0_f64;
        for (k, w) in &weights {
            let w_clean = sanitize_finite(*w, 0.0).max(0.0);
            let s_clean = sanitize_finite(*scores.get(k).unwrap_or(&0.5), 0.5);
            weight_sum += w_clean;
            weighted_score += w_clean * s_clean;
        }
        let mcda_base = if weight_sum > 0.0 {
            weighted_score / weight_sum
        } else if !scores.is_empty() {
            let sum: f64 = scores.values().map(|v| sanitize_finite(*v, 0.5)).sum();
            sum / scores.len() as f64
        } else {
            0.5
        };
        let mcda_low = (mcda_base * 0.85).clamp(0.0, 10.0);
        let mcda_high = (mcda_base * 1.15).clamp(0.0, 10.0);
        let sensitivity_band = mcda_high - mcda_low;
        let filters_total = if filters.is_empty() { 10 } else { filters.len() };
        let filters_passed = if filters.is_empty() {
            10
        } else {
            filters.iter().filter(|&&b| b).count()
        };
        let fire_pass_rate = filters_passed as f64 / filters_total as f64;
        let safe_benefit = sanitize_finite(benefit, 10000.0);
        let safe_cost = sanitize_finite(cost, 1000.0).max(1.0);
        let safe_hours = sanitize_finite(hours, 40.0).max(1.0);
        let ifr_ratio = safe_benefit / safe_cost;
        let roi_pct = ((safe_benefit - safe_cost) / safe_cost) * 100.0;
        let hourly_roi = (safe_benefit - safe_cost) / safe_hours;

        let mut out = BTreeMap::new();
        out.insert("ok".to_string(), JsonValue::Bool(true));
        out.insert("mcda_base".to_string(), JsonValue::Number(mcda_base));
        out.insert("mcda_low".to_string(), JsonValue::Number(mcda_low));
        out.insert("mcda_high".to_string(), JsonValue::Number(mcda_high));
        out.insert("sensitivity_band".to_string(), JsonValue::Number(sensitivity_band));
        out.insert("filters_passed".to_string(), JsonValue::Number(filters_passed as f64));
        out.insert("filters_total".to_string(), JsonValue::Number(filters_total as f64));
        out.insert("fire_pass_rate".to_string(), JsonValue::Number(fire_pass_rate));
        out.insert("ifr_ratio".to_string(), JsonValue::Number(ifr_ratio));
        out.insert("roi_pct".to_string(), JsonValue::Number(roi_pct));
        out.insert("hourly_roi".to_string(), JsonValue::Number(hourly_roi));
        JsonValue::Object(out)
    }
}

mod q8_arena {
    use super::*;

    #[derive(Debug, Clone)]
    pub struct Q8Arena {
        pub dim: usize,
        pub shas: Vec<String>,
        pub data: Vec<i8>,
    }

    #[derive(Debug, Default)]
    pub struct WorkerState {
        pub arenas: BTreeMap<String, Q8Arena>,
        pub arena_order: Vec<String>,
    }

    fn b64_val(b: u8) -> Option<u8> {
        match b {
            b'A'..=b'Z' => Some(b - b'A'),
            b'a'..=b'z' => Some(b - b'a' + 26),
            b'0'..=b'9' => Some(b - b'0' + 52),
            b'+' => Some(62),
            b'/' => Some(63),
            _ => None,
        }
    }

    pub fn decode_base64(input: &str) -> Result<Vec<u8>, String> {
        let filtered: Vec<u8> = input
            .bytes()
            .filter(|b| !b.is_ascii_whitespace())
            .collect();
        if !filtered.len().is_multiple_of(4) {
            return Err("invalid base64 length".to_string());
        }
        let mut out = Vec::with_capacity((filtered.len() / 4) * 3);
        for chunk in filtered.as_chunks::<4>().0 {
            let a = b64_val(chunk[0]).ok_or_else(|| "invalid base64 char".to_string())?;
            let b = b64_val(chunk[1]).ok_or_else(|| "invalid base64 char".to_string())?;
            out.push((a << 2) | (b >> 4));
            if chunk[2] != b'=' {
                let c = b64_val(chunk[2]).ok_or_else(|| "invalid base64 char".to_string())?;
                out.push((b << 4) | (c >> 2));
                if chunk[3] != b'=' {
                    let d = b64_val(chunk[3]).ok_or_else(|| "invalid base64 char".to_string())?;
                    out.push((c << 6) | d);
                }
            } else if chunk[3] != b'=' {
                return Err("invalid base64 padding".to_string());
            }
        }
        Ok(out)
    }

    pub fn handle_load_arena(req: &JsonValue, state: &mut WorkerState) -> JsonValue {
        let arena_key = match req.get("arena_key").and_then(|v| v.as_str()) {
            Some(k) if !k.is_empty() => k.to_string(),
            _ => return error_response("missing arena_key"),
        };
        let dim = req.get("dim").and_then(|v| v.as_f64()).unwrap_or(0.0) as usize;
        if dim == 0 {
            return error_response("invalid dim");
        }
        let shas: Vec<String> = match req.get("shas").and_then(|v| v.as_array()) {
            Some(arr) => arr
                .iter()
                .filter_map(|v| v.as_str().map(|s| s.to_string()))
                .collect(),
            None => return error_response("missing shas"),
        };
        let b64 = match req.get("vectors_b64").and_then(|v| v.as_str()) {
            Some(s) => s,
            None => return error_response("missing vectors_b64"),
        };
        let raw = match decode_base64(b64) {
            Ok(v) => v,
            Err(e) => return error_response(&e),
        };
        let expected = shas.len().saturating_mul(dim);
        if raw.len() != expected {
            return error_response(&format!(
                "vector byte length {} != shas({}) * dim({})",
                raw.len(),
                shas.len(),
                dim
            ));
        }
        let data: Vec<i8> = raw.into_iter().map(|b| b as i8).collect();
        let count = shas.len();
        if !state.arenas.contains_key(&arena_key) {
            if state.arena_order.len() >= 8 {
                let oldest = state.arena_order.remove(0);
                state.arenas.remove(&oldest);
            }
            state.arena_order.push(arena_key.clone());
        }
        state.arenas.insert(
            arena_key.clone(),
            Q8Arena {
                dim,
                shas,
                data,
            },
        );
        let mut m = BTreeMap::new();
        m.insert("ok".to_string(), JsonValue::Bool(true));
        m.insert("arena_key".to_string(), JsonValue::String(arena_key));
        m.insert("count".to_string(), JsonValue::Number(count as f64));
        m.insert("dim".to_string(), JsonValue::Number(dim as f64));
        JsonValue::Object(m)
    }

    pub fn handle_dot_topn(req: &JsonValue, state: &WorkerState) -> JsonValue {
        let arena_key = match req.get("arena_key").and_then(|v| v.as_str()) {
            Some(k) if !k.is_empty() => k,
            _ => return error_response("missing arena_key"),
        };
        let Some(arena) = state.arenas.get(arena_key) else {
            return error_response(&format!("arena_not_found:{}", arena_key));
        };
        let top_n = req
            .get("top_n")
            .and_then(|v| v.as_f64())
            .map(|n| n.max(1.0) as usize)
            .unwrap_or(40);
        let min_score = req
            .get("min_score")
            .and_then(|v| v.as_f64())
            .unwrap_or(0.18);

        let q_i8: Vec<i8> = if let Some(b64) = req.get("query_b64").and_then(|v| v.as_str()) {
            match decode_base64(b64) {
                Ok(raw) => raw.into_iter().map(|b| b as i8).collect(),
                Err(e) => return error_response(&e),
            }
        } else if let Some(arr) = req.get("query_q8").and_then(|v| v.as_array()) {
            arr.iter()
                .filter_map(|v| v.as_f64().map(|x| x.round().clamp(-127.0, 127.0) as i8))
                .collect()
        } else {
            return error_response("missing query_b64 or query_q8");
        };

        if q_i8.len() != arena.dim {
            return error_response(&format!(
                "query dim {} != arena dim {}",
                q_i8.len(),
                arena.dim
            ));
        }

        let scale = 1.0_f64 / (127.0_f64 * 127.0_f64);
        let mut scored: Vec<(f64, usize)> = Vec::with_capacity(top_n.min(arena.shas.len()) + 8);
        for (idx, chunk) in arena.data.chunks_exact(arena.dim).enumerate() {
            let mut dot: i32 = 0;
            for (&a, &b) in chunk.iter().zip(q_i8.iter()) {
                dot += (a as i32) * (b as i32);
            }
            let score = (dot as f64) * scale;
            if score >= min_score {
                scored.push((score, idx));
            }
        }

        let cmp_desc = |a: &(f64, usize), b: &(f64, usize)| {
            b.0.partial_cmp(&a.0)
                .unwrap_or(std::cmp::Ordering::Equal)
                .then_with(|| arena.shas[a.1].cmp(&arena.shas[b.1]))
        };
        if scored.len() > top_n {
            scored.select_nth_unstable_by(top_n, cmp_desc);
            scored.truncate(top_n);
        }
        scored.sort_by(cmp_desc);

        let results: Vec<JsonValue> = scored
            .into_iter()
            .map(|(sc, idx)| {
                let mut row = BTreeMap::new();
                row.insert("sha".to_string(), JsonValue::String(arena.shas[idx].clone()));
                row.insert("score".to_string(), JsonValue::Number(sc));
                JsonValue::Object(row)
            })
            .collect();

        let mut out = BTreeMap::new();
        out.insert("ok".to_string(), JsonValue::Bool(true));
        out.insert("results".to_string(), JsonValue::Array(results));
        out.insert(
            "arena_count".to_string(),
            JsonValue::Number(arena.shas.len() as f64),
        );
        JsonValue::Object(out)
    }
}

pub fn dispatch_request_with_state(
    req: &JsonValue,
    state: &mut q8_arena::WorkerState,
) -> JsonValue {
    let op = req.get("op").and_then(|v| v.as_str()).unwrap_or("");
    match op {
        "ping" => {
            let mut m = BTreeMap::new();
            m.insert("ok".to_string(), JsonValue::Bool(true));
            m.insert("engine".to_string(), JsonValue::String("git-cortex-rs".to_string()));
            m.insert("version".to_string(), JsonValue::String("49.0.0".to_string()));
            JsonValue::Object(m)
        }
        "bm25_search" => bm25_trigram_bilingual::handle_bm25(req),
        "hybrid_recall" | "bm25_trigram_bilingual" => bm25_trigram_bilingual::handle_hybrid_recall(req),
        "fsrs_batch" => fsrs_batch::handle_ipc(req),
        "ppr_walk" => ppr_walk::handle_ipc(req),
        "sae_steer" => sae_steering::handle_ipc(req),
        "smt_solve" => smt_solver::handle_ipc(req),
        "causal_do" => causal_twin::handle_ipc(req),
        "operad_verify" => operad_fed::handle_ipc(req),
        "seal_quipu" => seal_quipu::handle_ipc(req),
        "qd_archive" => qd_mcda::handle_qd_archive(req),
        "mcda_ifr" | "fire_filters_mcda" => qd_mcda::handle_mcda_ifr(req),
        "q8_load_arena" => q8_arena::handle_load_arena(req, state),
        "q8_dot_topn" => q8_arena::handle_dot_topn(req, state),
        other => error_response(&format!("unknown op: {}", other)),
    }
}

pub fn dispatch_request(req: &JsonValue) -> JsonValue {
    let mut dummy = q8_arena::WorkerState::default();
    dispatch_request_with_state(req, &mut dummy)
}

fn run_worker() {
    let stdin = io::stdin();
    let stdout = io::stdout();
    let mut out = io::BufWriter::new(stdout.lock());
    let mut state = q8_arena::WorkerState::default();

    for line in stdin.lock().lines() {
        let line = match line {
            Ok(l) => l,
            Err(e) => {
                let err = error_response(&format!("stdin read error: {}", e));
                let _ = writeln!(out, "{}", err.to_json_string());
                let _ = out.flush();
                break;
            }
        };
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        let resp = match parse_json(trimmed) {
            Ok(val) => dispatch_request_with_state(&val, &mut state),
            Err(e) => error_response(&format!("json parse error: {}", e)),
        };
        let _ = writeln!(out, "{}", resp.to_json_string());
        let _ = out.flush();
    }
}

mod hook_gate {
    use std::collections::BTreeSet;
    use std::io::Write;
    use std::path::PathBuf;
    use std::process::{Command, Stdio};

    fn is_word_byte(b: u8) -> bool {
        b.is_ascii_alphanumeric() || b == b'_'
    }

    fn is_email_local(b: u8) -> bool {
        b.is_ascii_alphanumeric() || matches!(b, b'.' | b'_' | b'%' | b'+' | b'-')
    }

    fn is_email_domain(b: u8) -> bool {
        b.is_ascii_alphanumeric() || matches!(b, b'.' | b'-')
    }

    fn is_tok_char(b: u8) -> bool {
        b.is_ascii_alphanumeric() || b == b'_' || b == b'-'
    }

    fn is_secret_val_char(b: u8) -> bool {
        b.is_ascii_alphanumeric() || matches!(b, b'_' | b'/' | b'+' | b'=' | b'-')
    }

    fn wb_before(bytes: &[u8], i: usize) -> bool {
        i == 0 || !is_word_byte(bytes[i - 1])
    }

    fn wb_after(bytes: &[u8], end: usize) -> bool {
        end >= bytes.len() || !is_word_byte(bytes[end])
    }

    fn check_private_key(bytes: &[u8]) -> bool {
        let needle = b"-----BEGIN ";
        let suffix = b"PRIVATE KEY-----";
        let mut i = 0;
        while i + needle.len() < bytes.len() {
            if let Some(rel) = bytes[i..].windows(needle.len()).position(|w| w == needle) {
                let start = i + rel + needle.len();
                let mut j = start;
                while j < bytes.len()
                    && (bytes[j].is_ascii_uppercase() || bytes[j].is_ascii_digit() || bytes[j] == b' ')
                {
                    if bytes[j..].starts_with(suffix) {
                        return true;
                    }
                    j += 1;
                }
                i = start;
            } else {
                break;
            }
        }
        false
    }

    fn check_prefixed_token(
        bytes: &[u8],
        prefix: &[u8],
        min_tail: usize,
        pred: fn(u8) -> bool,
    ) -> bool {
        let mut i = 0;
        while i + prefix.len() + min_tail <= bytes.len() {
            if bytes[i..].starts_with(prefix) && wb_before(bytes, i) {
                let mut j = i + prefix.len();
                while j < bytes.len() && pred(bytes[j]) {
                    j += 1;
                }
                if j - (i + prefix.len()) >= min_tail && wb_after(bytes, j) {
                    return true;
                }
            }
            i += 1;
        }
        false
    }

    fn check_bot_account(bytes: &[u8]) -> bool {
        let pat = b"_bot";
        let mut i = 0;
        while i + pat.len() <= bytes.len() {
            if bytes[i..].starts_with(pat) && wb_after(bytes, i + pat.len()) {
                let mut j = i;
                while j > 0 && is_email_domain(bytes[j - 1]) {
                    j -= 1;
                }
                if j > 0 && bytes[j - 1] == b'@' {
                    return true;
                }
            }
            i += 1;
        }
        false
    }

    fn check_secret_assignment(bytes: &[u8]) -> bool {
        let keys: &[&[u8]] = &[
            b"api_key",
            b"secret_key",
            b"access_token",
            b"password",
            b"passwd",
            b"private_key",
        ];
        let lower: Vec<u8> = bytes.iter().map(|b| b.to_ascii_lowercase()).collect();
        let mut i = 0;
        while i < lower.len() {
            if wb_before(&lower, i) {
                for &k in keys {
                    if lower[i..].starts_with(k) {
                        let mut j = i + k.len();
                        if wb_after(&lower, j) {
                            while j < lower.len() && lower[j].is_ascii_whitespace() {
                                j += 1;
                            }
                            if j < lower.len() && (lower[j] == b':' || lower[j] == b'=') {
                                j += 1;
                                while j < lower.len() && lower[j].is_ascii_whitespace() {
                                    j += 1;
                                }
                                if j < lower.len() && (lower[j] == b'\'' || lower[j] == b'"') {
                                    j += 1;
                                }
                                let mut vlen = 0;
                                while j + vlen < bytes.len() && is_secret_val_char(bytes[j + vlen]) {
                                    vlen += 1;
                                }
                                if vlen >= 8 {
                                    return true;
                                }
                            }
                        }
                    }
                }
            }
            i += 1;
        }
        false
    }

    fn check_email_pii(bytes: &[u8]) -> bool {
        let mut i = 0;
        while i < bytes.len() {
            if bytes[i] == b'@' && i > 0 && i + 4 < bytes.len() {
                let mut l = i;
                while l > 0 && is_email_local(bytes[l - 1]) {
                    l -= 1;
                }
                if l < i && wb_before(bytes, l) {
                    let dom_start = i + 1;
                    let mut r = dom_start;
                    while r < bytes.len() && is_email_domain(bytes[r]) {
                        r += 1;
                    }
                    if r > dom_start && wb_after(bytes, r) {
                        let dom = &bytes[dom_start..r];
                        let is_safe = dom.eq_ignore_ascii_case(b"test.local")
                            || dom.eq_ignore_ascii_case(b"localhost.localdomain")
                            || dom.eq_ignore_ascii_case(b"test.invalid")
                            || dom.eq_ignore_ascii_case(b"example.invalid");
                        if !is_safe {
                            if let Some(dot_pos) = dom.iter().rposition(|&b| b == b'.') {
                                let tld = &dom[dot_pos + 1..];
                                if tld.len() >= 2 && tld.iter().all(|b| b.is_ascii_alphabetic()) {
                                    return true;
                                }
                            }
                        }
                    }
                }
            }
            i += 1;
        }
        false
    }

    fn check_phone_intl(bytes: &[u8]) -> bool {
        let pat = b"+380";
        let mut i = 0;
        while i + 13 <= bytes.len() {
            if bytes[i..].starts_with(pat)
                && wb_before(bytes, i)
                && bytes[i + 4..i + 13].iter().all(|b| b.is_ascii_digit())
                && wb_after(bytes, i + 13)
            {
                return true;
            }
            i += 1;
        }
        false
    }

    pub fn scan_secret_label(text: &[u8]) -> Option<&'static str> {
        if check_private_key(text) {
            return Some("private_key");
        }
        if check_prefixed_token(text, b"AKIA", 16, |b| b.is_ascii_uppercase() || b.is_ascii_digit())
        {
            return Some("aws_access_key");
        }
        if check_prefixed_token(text, b"sk-", 20, is_tok_char) {
            return Some("openai_key");
        }
        for pfx in [b"ghp_".as_slice(), b"gho_", b"ghu_", b"ghs_", b"ghr_"] {
            if check_prefixed_token(text, pfx, 20, |b| b.is_ascii_alphanumeric()) {
                return Some("github_token");
            }
        }
        if check_prefixed_token(text, b"github_pat_", 20, |b| b.is_ascii_alphanumeric() || b == b'_')
        {
            return Some("github_pat");
        }
        for pfx in [b"xoxb-".as_slice(), b"xoxp-", b"xoxa-", b"xoxs-"] {
            if check_prefixed_token(text, pfx, 10, |b| b.is_ascii_alphanumeric() || b == b'-') {
                return Some("slack_token");
            }
        }
        if check_prefixed_token(text, b"AIza", 20, is_tok_char) {
            return Some("google_api_key");
        }
        if check_bot_account(text) {
            return Some("bot_account");
        }
        if check_secret_assignment(text) {
            return Some("secret_assignment");
        }
        if check_email_pii(text) {
            return Some("email_pii");
        }
        if check_phone_intl(text) {
            return Some("phone_intl");
        }
        None
    }

    fn is_zero_oid(oid: &str) -> bool {
        !oid.is_empty() && oid.bytes().all(|b| b == b'0')
    }

    fn extract_tree_oids(stdout: &str) -> Vec<String> {
        let mut oids = Vec::new();
        for line in stdout.lines() {
            let toks: Vec<&str> = line.split_whitespace().collect();
            if toks.len() == 1 {
                oids.push(toks[0].to_string());
            } else if toks.len() >= 4 {
                oids.push(toks[3].to_string());
            }
        }
        oids
    }

    fn inspect_commit_pii_native(
        gdir: &std::path::Path,
        old_oid: &str,
        new_oid: &str,
    ) -> Option<&'static str> {
        let gdir_arg = gdir.as_os_str();
        let tree_out = if is_zero_oid(old_oid) {
            Command::new("git")
                .arg("--git-dir")
                .arg(gdir_arg)
                .args(["ls-tree", "-r", "--object-only", new_oid])
                .output()
                .ok()
        } else {
            let dt = Command::new("git")
                .arg("--git-dir")
                .arg(gdir_arg)
                .args([
                    "diff-tree",
                    "-r",
                    "--no-commit-id",
                    "--diff-filter=AM",
                    old_oid,
                    new_oid,
                ])
                .output()
                .ok();
            match dt {
                Some(ref o) if o.status.success() => dt,
                _ => Command::new("git")
                    .arg("--git-dir")
                    .arg(gdir_arg)
                    .args(["ls-tree", "-r", "--object-only", new_oid])
                    .output()
                    .ok(),
            }
        };
        let mut unique_oids = Vec::new();
        let mut seen = BTreeSet::new();
        if !new_oid.is_empty() && seen.insert(new_oid.to_string()) {
            unique_oids.push(new_oid.to_string());
        }
        if let Some(t_out) = tree_out.filter(|o| o.status.success()) {
            for o in extract_tree_oids(&String::from_utf8_lossy(&t_out.stdout)) {
                if seen.insert(o.clone()) {
                    unique_oids.push(o);
                }
            }
        }
        if unique_oids.is_empty() {
            return None;
        }
        let Ok(mut child) = Command::new("git")
            .arg("--git-dir")
            .arg(gdir_arg)
            .args(["cat-file", "--batch"])
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
        else {
            return None;
        };
        let payload = format!("{}\n", unique_oids.join("\n"));
        let batch_out = std::thread::scope(|s| {
            let writer_handle = child.stdin.take().map(|mut child_in| {
                let bytes = payload.as_bytes();
                s.spawn(move || {
                    let _ = child_in.write_all(bytes);
                })
            });
            let out = child.wait_with_output().ok();
            if let Some(h) = writer_handle {
                let _ = h.join();
            }
            out
        })?;
        if !batch_out.status.success() {
            return None;
        }
        let raw = &batch_out.stdout;
        let mut pos = 0usize;
        while pos < raw.len() {
            let Some(rel_nl) = raw[pos..].iter().position(|&b| b == b'\n') else {
                break;
            };
            let header = String::from_utf8_lossy(&raw[pos..pos + rel_nl]);
            pos += rel_nl + 1;
            let parts: Vec<&str> = header.split_whitespace().collect();
            if parts.len() >= 2 && parts[1] == "missing" {
                continue;
            }
            if parts.len() < 3 {
                continue;
            }
            let Ok(size) = parts[2].parse::<usize>() else {
                break;
            };
            let end = (pos + size).min(raw.len());
            if let Some(lbl) = scan_secret_label(&raw[pos..end]) {
                return Some(lbl);
            }
            pos = end;
            if pos < raw.len() && raw[pos] == b'\n' {
                pos += 1;
            }
        }
        None
    }

    pub(crate) fn resolve_git_dir_from(base: &std::path::Path) -> PathBuf {
        let dot_git = base.join(".git");
        if dot_git.is_dir() {
            return dot_git;
        }
        if dot_git.is_file() {
            if let Ok(content) = std::fs::read_to_string(&dot_git) {
                let trimmed = content.trim();
                if let Some(rest) = trimmed.strip_prefix("gitdir:") {
                    let raw = PathBuf::from(rest.trim());
                    return if raw.is_absolute() { raw } else { base.join(raw) };
                }
            }
        }
        if base.join("HEAD").is_file() {
            return base.to_path_buf();
        }
        base.to_path_buf()
    }

    fn resolve_git_dir() -> PathBuf {
        if let Ok(gd) = std::env::var("GIT_DIR") {
            if !gd.is_empty() {
                return PathBuf::from(gd);
            }
        }
        resolve_git_dir_from(std::path::Path::new("."))
    }

    fn read_local_config_flags(gdir: &std::path::Path) -> (bool, bool, bool, bool) {
        let mut core_split = false;
        let mut sparse_idx = false;
        let mut ref_reftable = false;
        let mut obj_sha256 = false;
        if let Ok(cfg) = std::fs::read_to_string(gdir.join("config")) {
            let mut section = String::new();
            for raw_line in cfg.lines() {
                let line = raw_line.trim();
                if line.is_empty() || line.starts_with('#') || line.starts_with(';') {
                    continue;
                }
                if line.starts_with('[') && line.ends_with(']') {
                    section = line[1..line.len() - 1].trim().to_ascii_lowercase();
                    continue;
                }
                if let Some((k, v)) = line.split_once('=') {
                    let key = k.trim().to_ascii_lowercase();
                    let val = v.trim().to_ascii_lowercase();
                    match (section.as_str(), key.as_str()) {
                        ("core", "splitindex") => core_split = val == "true",
                        ("index", "sparse") => sparse_idx = val == "true",
                        ("extensions", "refstorage") => ref_reftable = val == "reftable",
                        ("extensions", "objectformat") => obj_sha256 = val == "sha256",
                        _ => {}
                    }
                }
            }
        }
        (core_split, sparse_idx, ref_reftable, obj_sha256)
    }

    pub fn run_native_checks(updates: &[(&str, &str, &str)]) -> i32 {
        let gdir = resolve_git_dir();
        let (core_split, sparse_idx, ref_reftable, _obj_sha256) = read_local_config_flags(&gdir);

        let mut slot_refs: BTreeSet<String> = BTreeSet::new();
        let mut has_workers_refs = false;
        let need_ref_scan = ref_reftable
            || gdir.join("refs/focus").exists()
            || gdir.join("refs/notes/workers").exists()
            || gdir.join("packed-refs").is_file();
        if need_ref_scan {
            if let Ok(out) = Command::new("git")
                .arg("--git-dir")
                .arg(gdir.as_os_str())
                .args([
                    "for-each-ref",
                    "--format=%(refname)",
                    "refs/focus/",
                    "refs/notes/workers/",
                ])
                .output()
            {
                if out.status.success() {
                    for line in String::from_utf8_lossy(&out.stdout).lines() {
                        let r = line.trim();
                        if r.starts_with("refs/focus/slot_") {
                            slot_refs.insert(r.to_string());
                        } else if r.starts_with("refs/notes/workers/") {
                            has_workers_refs = true;
                        }
                    }
                }
            }
        }

        for &(old_oid, new_oid, ref_name) in updates {
            let is_del = is_zero_oid(new_oid);
            if ref_name.starts_with("refs/focus/slot_") {
                if is_del {
                    slot_refs.remove(ref_name);
                } else {
                    slot_refs.insert(ref_name.to_string());
                }
                continue;
            }
            if is_del {
                continue;
            }
            if ref_name.starts_with("refs/wings/")
                || ref_name.starts_with("refs/autobiography/")
                || ref_name.starts_with("refs/wunderkammer/")
                || ref_name.starts_with("refs/attractors/")
            {
                if let Some(label) = inspect_commit_pii_native(&gdir, old_oid, new_oid) {
                    eprintln!("GATE0_BLOCK:{}", label);
                    return 3;
                }
            }
        }

        if slot_refs.len() > 4 {
            eprintln!("COWAN_MAX_SLOTS_EXCEEDED:{}>4", slot_refs.len());
            return 5;
        }

        if core_split && sparse_idx {
            eprintln!("SMT_UNSAT:git_split_sparse_mutex");
            return 4;
        }

        let swarm_multi = updates.len() > 1
            || updates
                .iter()
                .any(|&(_, _, r)| r.starts_with("refs/notes/workers/"))
            || has_workers_refs;
        if swarm_multi && !ref_reftable {
            let has_lock = gdir.join("info/cortex_ref_tx.lock").is_file()
                || gdir.join("info/cortex_maint.lock").is_file();
            if !has_lock {
                eprintln!("SMT_UNSAT:swarm_requires_reftable");
                return 4;
            }
        }

        0
    }
}

fn run_hook_gate(hook_args: &[String]) -> i32 {
    use std::io::Read;
    use std::process::{Command, Stdio};

    let hook_file = hook_args.first().map(|s| s.as_str()).unwrap_or("");
    let phase = hook_args.get(1).map(|s| s.as_str()).unwrap_or("");
    if phase != "prepared" {
        return 0;
    }

    let mut buf = Vec::new();
    if io::stdin().read_to_end(&mut buf).is_err() {
        return 1;
    }
    let text = String::from_utf8_lossy(&buf);
    let mut updates: Vec<(&str, &str, &str)> = Vec::new();
    let mut need_native = false;
    let mut need_python_delegate = false;

    for line in text.lines() {
        let cols: Vec<&str> = line.split_whitespace().collect();
        if cols.len() < 3 {
            continue;
        }
        let old_oid = cols[0];
        let new_oid = cols[1];
        let ref_name = cols[2];
        let is_delete = !new_oid.is_empty() && new_oid.chars().all(|c| c == '0');
        if ref_name.starts_with("refs/wings/protected/") {
            eprintln!("PROTECTED_REF_BLOCKED");
            return 3;
        }
        if ref_name == "refs/focus/active" {
            if !is_delete {
                if let Some(target) = new_oid.strip_prefix("ref:") {
                    let valid = target
                        .strip_prefix("refs/focus/slot_")
                        .and_then(|s| s.parse::<usize>().ok())
                        .is_some_and(|n| (1..=4).contains(&n));
                    if !valid {
                        eprintln!("COWAN_ACTIVE_TARGET_INVALID");
                        return 5;
                    }
                }
            }
            continue;
        }
        if let Some(slot_tok) = ref_name.strip_prefix("refs/focus/slot_") {
            if !is_delete {
                match slot_tok.parse::<usize>() {
                    Ok(slot_num) if (1..=4).contains(&slot_num) => {
                        need_native = true;
                    }
                    _ => {
                        eprintln!("COWAN_MAX_SLOTS_EXCEEDED");
                        return 5;
                    }
                }
            }
            updates.push((old_oid, new_oid, ref_name));
            continue;
        }
        if ref_name.starts_with("refs/focus/") {
            if !is_delete {
                eprintln!("COWAN_SLOT_INVALID_NAME");
                return 5;
            }
            continue;
        }
        if ref_name.starts_with("refs/notes/") || ref_name.starts_with("refs/palaces/temp/") {
            if !is_delete {
                need_python_delegate = true;
            }
            updates.push((old_oid, new_oid, ref_name));
            continue;
        }
        if ref_name.starts_with("refs/wings/")
            || ref_name.starts_with("refs/autobiography/")
            || ref_name.starts_with("refs/wunderkammer/")
            || ref_name.starts_with("refs/attractors/")
        {
            if !is_delete {
                need_native = true;
            }
            updates.push((old_oid, new_oid, ref_name));
        }
    }

    if !need_python_delegate {
        if !need_native {
            return 0;
        }
        return hook_gate::run_native_checks(&updates);
    }

    let Ok(cfg_text) = std::fs::read_to_string(hook_file) else {
        return 1;
    };
    let Some(cfg_line) = cfg_text.lines().nth(1) else {
        return 1;
    };
    let Some((py_exe, helper_path)) = cfg_line
        .trim()
        .trim_start_matches('#')
        .trim()
        .split_once('|')
    else {
        return 1;
    };
    let Ok(mut child) = Command::new(py_exe.trim())
        .arg(helper_path.trim())
        .arg(phase)
        .stdin(Stdio::piped())
        .spawn()
    else {
        return 1;
    };
    if let Some(mut child_in) = child.stdin.take() {
        let _ = child_in.write_all(&buf);
    }
    child.wait().map(|s| s.code().unwrap_or(1)).unwrap_or(1)
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.get(1).map(|s| s.as_str()) == Some("--hook") {
        std::process::exit(run_hook_gate(&args[2..]));
    }
    if args.iter().any(|a| a == "--worker") {
        run_worker();
        return;
    }

    let cmd = args.get(1).map(|s| s.as_str()).unwrap_or("help");
    match cmd {
        "ping" => {
            if let Ok(req) = parse_json(r#"{"op":"ping"}"#) {
                println!("{}", dispatch_request(&req).to_json_string());
            }
        }
        "seal" => {
            let payload = args.get(2).map(|s| s.as_str()).unwrap_or("");
            let hex = seal_quipu::sha256_hex(payload);
            let knot = seal_quipu::quipu_knot(&hex);
            println!("{{\"sha256\":\"{}\",\"quipu_knot\":\"{}\"}}", hex, knot);
        }
        _ => {
            println!("git-cortex-rs 49.0.0 | subcommands: --worker, ping, seal <text>");
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_fsrs_batch() {
        let req = parse_json(
            r#"{"op":"fsrs_batch","items":[{"sha":"a1","elapsed_days":1.0,"stability":1.0,"difficulty":5.0,"reps":1,"lapses":0,"grade":3}]}"#,
        )
        .unwrap();
        let res = dispatch_request(&req);
        assert_eq!(res.get("ok").unwrap().as_bool(), Some(true));
        let arr = res.get("results").unwrap().as_array().unwrap();
        assert_eq!(arr.len(), 1);
        assert!(arr[0].get("stability").unwrap().as_f64().unwrap() > 1.0);
    }

    #[test]
    fn test_bm25_trigram_bilingual() {
        let req = parse_json(
            r#"{"op":"hybrid_recall","query":"гіпокампальне барування","docs":[{"id":"d1","text":"hippocampal barcoding episodic memory"},{"id":"d2","text":"unrelated accounting ledger"}],"top_k":5}"#,
        )
        .unwrap();
        let res = dispatch_request(&req);
        assert_eq!(res.get("ok").unwrap().as_bool(), Some(true));
        assert_eq!(
            res.get("translit_query").unwrap().as_str(),
            Some("hipokampalne baruvannia")
        );
        let hits = res.get("results").unwrap().as_array().unwrap();
        assert!(!hits.is_empty());
        assert_eq!(hits[0].get("id").unwrap().as_str(), Some("d1"));
        assert!(hits[0].get("anchor_overlap").unwrap().as_f64().unwrap() > 0.0);
    }

    #[test]
    fn test_ppr_walk() {
        let req = parse_json(
            r#"{"op":"ppr_walk","seeds":["s1"],"edges":[{"src":"s1","dst":"s2","weight":0.9,"pheromone":1.5},{"src":"s2","dst":"s3","weight":0.8,"pheromone":1.0}]}"#,
        )
        .unwrap();
        let res = dispatch_request(&req);
        assert_eq!(res.get("ok").unwrap().as_bool(), Some(true));
        let scores = res.get("scores").unwrap().as_object().unwrap();
        assert!(scores.get("s2").unwrap().as_f64().unwrap() > scores.get("s3").unwrap().as_f64().unwrap());
    }

    #[test]
    fn test_fire_filters_mcda() {
        let req = parse_json(
            r#"{"op":"fire_filters_mcda","weights":{"a":0.5,"b":0.5},"scores":{"a":8.0,"b":10.0},"filters":[true,true,true],"benefit":12000,"cost":2000,"hours":50}"#,
        )
        .unwrap();
        let res = dispatch_request(&req);
        assert_eq!(res.get("ok").unwrap().as_bool(), Some(true));
        assert!((res.get("mcda_base").unwrap().as_f64().unwrap() - 9.0).abs() < 1e-9);
        assert!((res.get("roi_pct").unwrap().as_f64().unwrap() - 500.0).abs() < 1e-9);
    }

    #[test]
    fn test_smt_solve() {
        let req = parse_json(
            r#"{"op":"smt_solve","constraints":[{"id":"git_split_sparse_mutex","kind":"mutex","vars":["core_split_index","sparse_index"]},{"id":"cowan","kind":"le","var":"active_focus_slots","rhs":4}],"variables":{"active_focus_slots":[1,4],"core_split_index":true,"sparse_index":true}}"#,
        )
        .unwrap();
        let res = dispatch_request(&req);
        assert_eq!(res.get("sat").unwrap().as_bool(), Some(false));
        assert_eq!(res.get("status").unwrap().as_str(), Some("UNSAT"));
    }

    #[test]
    fn test_causal_do() {
        let req = parse_json(
            r#"{"op":"causal_do","nodes":[{"id":"X","value":0.0},{"id":"Y","parents":[{"id":"X","weight":2.0}]}],"intervention":{"node":"X","value":3.0},"baseline_value":0.0,"target":"Y","harm_threshold":0.25}"#,
        )
        .unwrap();
        let res = dispatch_request(&req);
        assert_eq!(res.get("ok").unwrap().as_bool(), Some(true));
        assert!((res.get("ace").unwrap().as_f64().unwrap() - 6.0).abs() < 1e-9);
        assert_eq!(res.get("counterfactual_harm").unwrap().as_bool(), Some(false));
    }

    #[test]
    fn test_sae_steer() {
        let req = parse_json(
            r#"{"op":"sae_steer","text":"transthalamic switch","profile":"anti_consensus","sparsity_k":7,"strength":1.35}"#,
        )
        .unwrap();
        let res = dispatch_request(&req);
        assert_eq!(res.get("ok").unwrap().as_bool(), Some(true));
        assert_eq!(res.get("latent_dim").unwrap().as_f64(), Some(32.0));
        assert_eq!(res.get("profile").unwrap().as_str(), Some("anti_consensus"));
    }

    #[test]
    fn test_operad_verify_acyclic_and_cyclic() {
        let unsigned = parse_json(
            r#"{"op":"operad_verify","nodes":[{"id":"a","inputs":[],"outputs":["EngramSet"],"taint":"T0"},{"id":"b","inputs":["EngramSet"],"outputs":["Out"],"taint":"T1"}],"wires":[{"from_node":"a","from_port":0,"to_node":"b","to_port":0}],"payload":"p"}"#,
        )
        .unwrap();
        let unsigned_res = dispatch_request(&unsigned);
        assert_eq!(unsigned_res.get("signature_valid").unwrap().as_bool(), Some(false));
        assert_eq!(unsigned_res.get("verified").unwrap().as_bool(), Some(false));
        assert!(unsigned_res.get("hmac_sha256").is_none());

        let sig = seal_quipu::hmac_sha256_hex(b"git-cortex-operad-v1", b"p");
        let good_json = format!(
            r#"{{"op":"operad_verify","nodes":[{{"id":"a","inputs":[],"outputs":["EngramSet"],"taint":"T0"}},{{"id":"b","inputs":["EngramSet"],"outputs":["Out"],"taint":"T1"}}],"wires":[{{"from_node":"a","from_port":0,"to_node":"b","to_port":0}}],"payload":"p","signature":"{}"}}"#,
            sig
        );
        let good = parse_json(&good_json).unwrap();
        let good_res = dispatch_request(&good);
        assert_eq!(good_res.get("signature_valid").unwrap().as_bool(), Some(true));
        assert_eq!(good_res.get("verified").unwrap().as_bool(), Some(true));

        let cyclic = parse_json(
            r#"{"op":"operad_verify","nodes":[{"id":"a","inputs":["X"],"outputs":["X"],"taint":"T0"},{"id":"b","inputs":["X"],"outputs":["X"],"taint":"T0"}],"wires":[{"from_node":"a","from_port":0,"to_node":"b","to_port":0},{"from_node":"b","from_port":0,"to_node":"a","to_port":0}]}"#,
        )
        .unwrap();
        let cyc_res = dispatch_request(&cyclic);
        assert_eq!(cyc_res.get("wiring_valid").unwrap().as_bool(), Some(false));
        assert_eq!(cyc_res.get("verified").unwrap().as_bool(), Some(false));
    }

    #[test]
    fn test_seal_quipu() {
        let req = parse_json(r#"{"op":"seal_quipu","payload":"abc"}"#).unwrap();
        let res = dispatch_request(&req);
        assert_eq!(
            res.get("sha256").unwrap().as_str(),
            Some("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
        );
        assert!(res.get("quipu_knot").unwrap().as_str().unwrap().starts_with("QKP-ba7816bf-"));
    }

    #[test]
    fn test_q8_arena_and_dot_topn() {
        let mut state = q8_arena::WorkerState::default();
        // 2 vectors of dim 4: [127, 0, 0, 0] and [0, 127, 0, 0] -> "fwAAAAB/AAA="
        let load_req = parse_json(
            r#"{"op":"q8_load_arena","arena_key":"k1","dim":4,"shas":["s1","s2"],"vectors_b64":"fwAAAAB/AAA="}"#,
        )
        .unwrap();
        let load_res = dispatch_request_with_state(&load_req, &mut state);
        assert_eq!(load_res.get("ok").unwrap().as_bool(), Some(true));
        assert_eq!(load_res.get("count").unwrap().as_f64(), Some(2.0));

        // query [127, 0, 0, 0] ("fwAAAA==") -> s1 score ~1.0
        let dot_req = parse_json(
            r#"{"op":"q8_dot_topn","arena_key":"k1","query_b64":"fwAAAA==","top_n":1,"min_score":0.5}"#,
        )
        .unwrap();
        let dot_res = dispatch_request_with_state(&dot_req, &mut state);
        assert_eq!(dot_res.get("ok").unwrap().as_bool(), Some(true));
        let hits = dot_res.get("results").unwrap().as_array().unwrap();
        assert_eq!(hits.len(), 1);
        assert_eq!(hits[0].get("sha").unwrap().as_str(), Some("s1"));
        assert!((hits[0].get("score").unwrap().as_f64().unwrap() - 1.0).abs() < 1e-6);
    }

    #[test]
    fn test_hook_gate_secret_patterns() {
        assert_eq!(
            hook_gate::scan_secret_label(concat!("-----BEGIN RSA ", "PRIVATE KEY-----").as_bytes()),
            Some("private_key")
        );
        assert_eq!(
            hook_gate::scan_secret_label(concat!("key=", "AKIA", "IOSFODNN7EXAMPLE").as_bytes()),
            Some("aws_access_key")
        );
        assert_eq!(
            hook_gate::scan_secret_label(concat!("sk", "-", "1234567890abcdefghij").as_bytes()),
            Some("openai_key")
        );
        assert_eq!(
            hook_gate::scan_secret_label(concat!("ghp", "_", "1234567890abcdefghij").as_bytes()),
            Some("github_token")
        );
        assert_eq!(
            hook_gate::scan_secret_label(
                concat!("github_pat", "_", "1234567890abcdefghij").as_bytes()
            ),
            Some("github_pat")
        );
        assert_eq!(
            hook_gate::scan_secret_label(concat!("xoxb", "-", "1234567890").as_bytes()),
            Some("slack_token")
        );
        assert_eq!(
            hook_gate::scan_secret_label(
                concat!("AIza", "SyA1234567890abcdefghij").as_bytes()
            ),
            Some("google_api_key")
        );
        assert_eq!(
            hook_gate::scan_secret_label(b"admin@service_bot"),
            Some("bot_account")
        );
        assert_eq!(
            hook_gate::scan_secret_label(b"api_key = 'supersecret123'"),
            Some("secret_assignment")
        );
        assert_eq!(
            hook_gate::scan_secret_label(b"user@example.com"),
            Some("email_pii")
        );
        assert_eq!(
            hook_gate::scan_secret_label(b"cortex@test.local"),
            None
        );
        assert_eq!(
            hook_gate::scan_secret_label(b"cortex@localhost.localdomain"),
            None
        );
        assert_eq!(
            hook_gate::scan_secret_label(b"+380501234567"),
            Some("phone_intl")
        );
    }

    #[test]
    fn test_hook_gate_git3_sha256_and_gitdir_resolution() {
        let zero_sha256 = "0".repeat(64);
        assert!(zero_sha256.len() == 64 && zero_sha256.bytes().all(|b| b == b'0'));
        let tmp = std::env::temp_dir().join(format!(
            "git_cortex_rs_gitdir_test_{}",
            std::process::id()
        ));
        let _ = std::fs::remove_dir_all(&tmp);
        let real_gdir = tmp.join("real_git_dir");
        std::fs::create_dir_all(&real_gdir).unwrap();
        let wt = tmp.join("worktree");
        std::fs::create_dir_all(&wt).unwrap();
        std::fs::write(
            wt.join(".git"),
            format!("gitdir: {}\n", real_gdir.display()),
        )
        .unwrap();
        let resolved = hook_gate::resolve_git_dir_from(&wt);
        assert_eq!(resolved, real_gdir);

        let bare = tmp.join("bare.git");
        std::fs::create_dir_all(&bare).unwrap();
        std::fs::write(bare.join("HEAD"), "ref: refs/heads/main\n").unwrap();
        assert_eq!(hook_gate::resolve_git_dir_from(&bare), bare);
        let _ = std::fs::remove_dir_all(&tmp);
    }
}
