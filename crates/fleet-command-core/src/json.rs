//! Minimal JSON value, parser and printer (std only).
//! The printer matches python `json.dumps(obj, indent=2, sort_keys=True)`.

#[derive(Debug, Clone, PartialEq)]
pub enum Json {
    Null,
    Bool(bool),
    Int(i64),
    Float(f64),
    Str(String),
    Arr(Vec<Json>),
    Obj(Vec<(String, Json)>),
}

impl Json {
    pub fn str(s: &str) -> Json {
        Json::Str(s.to_string())
    }

    pub fn obj(pairs: Vec<(&str, Json)>) -> Json {
        let mut out = Vec::new();
        for (k, v) in pairs {
            out.push((k.to_string(), v));
        }
        Json::Obj(out)
    }

    pub fn arr(items: Vec<Json>) -> Json {
        Json::Arr(items)
    }

    pub fn get(&self, key: &str) -> Option<&Json> {
        match self {
            Json::Obj(pairs) => {
                for (k, v) in pairs.iter() {
                    if k == key {
                        return Some(v);
                    }
                }
                None
            }
            _ => None,
        }
    }

    pub fn as_str(&self) -> Option<&str> {
        match self {
            Json::Str(s) => Some(s.as_str()),
            _ => None,
        }
    }

    pub fn as_i64(&self) -> Option<i64> {
        match self {
            Json::Int(i) => Some(*i),
            _ => None,
        }
    }

    pub fn as_bool(&self) -> Option<bool> {
        match self {
            Json::Bool(b) => Some(*b),
            _ => None,
        }
    }

    pub fn as_arr(&self) -> Option<&Vec<Json>> {
        match self {
            Json::Arr(a) => Some(a),
            _ => None,
        }
    }

    pub fn as_obj(&self) -> Option<&Vec<(String, Json)>> {
        match self {
            Json::Obj(o) => Some(o),
            _ => None,
        }
    }

    pub fn to_string_sorted(&self) -> String {
        let mut out = String::new();
        write_value(self, 0, &mut out);
        out
    }
}

fn push_indent(level: usize, out: &mut String) {
    for _ in 0..level {
        out.push_str("  ");
    }
}

fn write_string(s: &str, out: &mut String) {
    out.push('"');
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{08}' => out.push_str("\\b"),
            '\u{0c}' => out.push_str("\\f"),
            _ => {
                let code = c as u32;
                if code < 0x20 || code > 0x7f {
                    if code >= 0x10000 {
                        let v = code - 0x10000;
                        let hi = 0xd800 + (v >> 10);
                        let lo = 0xdc00 + (v & 0x3ff);
                        out.push_str(&format!("\\u{:04x}\\u{:04x}", hi, lo));
                    } else {
                        out.push_str(&format!("\\u{:04x}", code));
                    }
                } else {
                    out.push(c);
                }
            }
        }
    }
    out.push('"');
}

fn write_float(f: f64, out: &mut String) {
    if f.is_nan() {
        out.push_str("NaN");
    } else if f.is_infinite() {
        if f > 0.0 {
            out.push_str("Infinity");
        } else {
            out.push_str("-Infinity");
        }
    } else {
        let s = format!("{:?}", f);
        out.push_str(&s);
    }
}

fn write_value(v: &Json, level: usize, out: &mut String) {
    match v {
        Json::Null => out.push_str("null"),
        Json::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
        Json::Int(i) => out.push_str(&i.to_string()),
        Json::Float(f) => write_float(*f, out),
        Json::Str(s) => write_string(s, out),
        Json::Arr(items) => {
            if items.is_empty() {
                out.push_str("[]");
                return;
            }
            out.push_str("[\n");
            let mut first = true;
            for item in items.iter() {
                if !first {
                    out.push_str(",\n");
                }
                first = false;
                push_indent(level + 1, out);
                write_value(item, level + 1, out);
            }
            out.push('\n');
            push_indent(level, out);
            out.push(']');
        }
        Json::Obj(pairs) => {
            if pairs.is_empty() {
                out.push_str("{}");
                return;
            }
            let mut sorted: Vec<&(String, Json)> = pairs.iter().collect();
            // python sorts str keys by code point; Rust str ordering is by UTF-8 bytes, which is the same order.
            sorted.sort_by(|a, b| a.0.cmp(&b.0));
            out.push_str("{\n");
            let mut first = true;
            for pair in sorted {
                if !first {
                    out.push_str(",\n");
                }
                first = false;
                push_indent(level + 1, out);
                write_string(&pair.0, out);
                out.push_str(": ");
                write_value(&pair.1, level + 1, out);
            }
            out.push('\n');
            push_indent(level, out);
            out.push('}');
        }
    }
}

struct Parser {
    bytes: Vec<u8>,
    pos: usize,
}

fn err_at(pos: usize, msg: &str) -> String {
    format!("{} at byte {}", msg, pos)
}

impl Parser {
    fn skip_ws(&mut self) {
        while self.pos < self.bytes.len() {
            let b = self.bytes[self.pos];
            if b == b' ' || b == b'\n' || b == b'\r' || b == b'\t' {
                self.pos += 1;
            } else {
                break;
            }
        }
    }

    fn peek(&self) -> Option<u8> {
        if self.pos < self.bytes.len() {
            Some(self.bytes[self.pos])
        } else {
            None
        }
    }

    fn expect_word(&mut self, word: &str, value: Json) -> Result<Json, String> {
        let w = word.as_bytes();
        if self.bytes.len() >= self.pos + w.len() && &self.bytes[self.pos..self.pos + w.len()] == w {
            self.pos += w.len();
            Ok(value)
        } else {
            Err(err_at(self.pos, "invalid literal"))
        }
    }

    fn parse_value(&mut self, depth: usize) -> Result<Json, String> {
        if depth > 512 {
            return Err(err_at(self.pos, "nesting too deep"));
        }
        self.skip_ws();
        match self.peek() {
            None => Err(err_at(self.pos, "unexpected end of input")),
            Some(b'n') => self.expect_word("null", Json::Null),
            Some(b't') => self.expect_word("true", Json::Bool(true)),
            Some(b'f') => self.expect_word("false", Json::Bool(false)),
            Some(b'"') => {
                let s = self.parse_string()?;
                Ok(Json::Str(s))
            }
            Some(b'[') => self.parse_array(depth),
            Some(b'{') => self.parse_object(depth),
            Some(b) => {
                if b == b'-' || (b >= b'0' && b <= b'9') {
                    self.parse_number()
                } else {
                    Err(err_at(self.pos, "unexpected character"))
                }
            }
        }
    }

    fn parse_array(&mut self, depth: usize) -> Result<Json, String> {
        self.pos += 1;
        let mut items = Vec::new();
        self.skip_ws();
        if self.peek() == Some(b']') {
            self.pos += 1;
            return Ok(Json::Arr(items));
        }
        loop {
            let v = self.parse_value(depth + 1)?;
            items.push(v);
            self.skip_ws();
            match self.peek() {
                Some(b',') => {
                    self.pos += 1;
                }
                Some(b']') => {
                    self.pos += 1;
                    return Ok(Json::Arr(items));
                }
                _ => return Err(err_at(self.pos, "expected ',' or ']'")),
            }
        }
    }

    fn parse_object(&mut self, depth: usize) -> Result<Json, String> {
        self.pos += 1;
        let mut pairs: Vec<(String, Json)> = Vec::new();
        self.skip_ws();
        if self.peek() == Some(b'}') {
            self.pos += 1;
            return Ok(Json::Obj(pairs));
        }
        loop {
            self.skip_ws();
            if self.peek() != Some(b'"') {
                return Err(err_at(self.pos, "expected string key"));
            }
            let k = self.parse_string()?;
            self.skip_ws();
            if self.peek() != Some(b':') {
                return Err(err_at(self.pos, "expected ':'"));
            }
            self.pos += 1;
            let v = self.parse_value(depth + 1)?;
            pairs.push((k, v));
            self.skip_ws();
            match self.peek() {
                Some(b',') => {
                    self.pos += 1;
                }
                Some(b'}') => {
                    self.pos += 1;
                    return Ok(Json::Obj(pairs));
                }
                _ => return Err(err_at(self.pos, "expected ',' or '}'")),
            }
        }
    }

    fn parse_hex4(&mut self) -> Result<u32, String> {
        if self.pos + 4 > self.bytes.len() {
            return Err(err_at(self.pos, "short \\u escape"));
        }
        let mut v: u32 = 0;
        for i in 0..4 {
            let b = self.bytes[self.pos + i];
            let d = match b {
                b'0'..=b'9' => (b - b'0') as u32,
                b'a'..=b'f' => (b - b'a') as u32 + 10,
                b'A'..=b'F' => (b - b'A') as u32 + 10,
                _ => return Err(err_at(self.pos + i, "bad hex digit")),
            };
            v = v * 16 + d;
        }
        self.pos += 4;
        Ok(v)
    }

    fn parse_string(&mut self) -> Result<String, String> {
        self.pos += 1;
        let mut raw: Vec<u8> = Vec::new();
        loop {
            let b = match self.peek() {
                None => return Err(err_at(self.pos, "unterminated string")),
                Some(b) => b,
            };
            if b == b'"' {
                self.pos += 1;
                break;
            }
            if b < 0x20 {
                return Err(err_at(self.pos, "control character in string"));
            }
            if b != b'\\' {
                raw.push(b);
                self.pos += 1;
                continue;
            }
            self.pos += 1;
            let e = match self.peek() {
                None => return Err(err_at(self.pos, "unterminated escape")),
                Some(e) => e,
            };
            self.pos += 1;
            match e {
                b'"' => raw.push(b'"'),
                b'\\' => raw.push(b'\\'),
                b'/' => raw.push(b'/'),
                b'b' => raw.push(8),
                b'f' => raw.push(12),
                b'n' => raw.push(b'\n'),
                b'r' => raw.push(b'\r'),
                b't' => raw.push(b'\t'),
                b'u' => {
                    let first = self.parse_hex4()?;
                    let mut code = first;
                    if first >= 0xd800 && first < 0xdc00 {
                        if self.peek() == Some(b'\\')
                            && self.pos + 1 < self.bytes.len()
                            && self.bytes[self.pos + 1] == b'u'
                        {
                            self.pos += 2;
                            let second = self.parse_hex4()?;
                            if second >= 0xdc00 && second < 0xe000 {
                                code = 0x10000 + ((first - 0xd800) << 10) + (second - 0xdc00);
                            } else {
                                return Err(err_at(self.pos, "bad low surrogate"));
                            }
                        } else {
                            return Err(err_at(self.pos, "lone high surrogate"));
                        }
                    } else if first >= 0xdc00 && first < 0xe000 {
                        return Err(err_at(self.pos, "lone low surrogate"));
                    }
                    match char::from_u32(code) {
                        Some(c) => {
                            let mut buf = [0u8; 4];
                            let s = c.encode_utf8(&mut buf);
                            raw.extend_from_slice(s.as_bytes());
                        }
                        None => return Err(err_at(self.pos, "invalid code point")),
                    }
                }
                _ => return Err(err_at(self.pos - 1, "bad escape")),
            }
        }
        match String::from_utf8(raw) {
            Ok(s) => Ok(s),
            Err(_) => Err(err_at(self.pos, "invalid utf-8")),
        }
    }

    fn parse_number(&mut self) -> Result<Json, String> {
        let start = self.pos;
        let mut is_float = false;
        if self.peek() == Some(b'-') {
            self.pos += 1;
        }
        match self.peek() {
            Some(b'0') => {
                self.pos += 1;
            }
            Some(b) if b >= b'1' && b <= b'9' => {
                while let Some(d) = self.peek() {
                    if d >= b'0' && d <= b'9' {
                        self.pos += 1;
                    } else {
                        break;
                    }
                }
            }
            _ => return Err(err_at(self.pos, "bad number")),
        }
        if self.peek() == Some(b'.') {
            is_float = true;
            self.pos += 1;
            let mut digits = 0;
            while let Some(d) = self.peek() {
                if d >= b'0' && d <= b'9' {
                    self.pos += 1;
                    digits += 1;
                } else {
                    break;
                }
            }
            if digits == 0 {
                return Err(err_at(self.pos, "bad fraction"));
            }
        }
        if self.peek() == Some(b'e') || self.peek() == Some(b'E') {
            is_float = true;
            self.pos += 1;
            if self.peek() == Some(b'+') || self.peek() == Some(b'-') {
                self.pos += 1;
            }
            let mut digits = 0;
            while let Some(d) = self.peek() {
                if d >= b'0' && d <= b'9' {
                    self.pos += 1;
                    digits += 1;
                } else {
                    break;
                }
            }
            if digits == 0 {
                return Err(err_at(self.pos, "bad exponent"));
            }
        }
        let text = String::from_utf8_lossy(&self.bytes[start..self.pos]).to_string();
        if !is_float {
            if let Ok(i) = text.parse::<i64>() {
                return Ok(Json::Int(i));
            }
        }
        match text.parse::<f64>() {
            Ok(f) => Ok(Json::Float(f)),
            Err(_) => Err(err_at(start, "bad number")),
        }
    }
}

/// Parse a complete JSON document; trailing garbage is rejected with its byte offset.
pub fn parse(text: &str) -> Result<Json, String> {
    let mut p = Parser {
        bytes: text.as_bytes().to_vec(),
        pos: 0,
    };
    let v = p.parse_value(0)?;
    p.skip_ws();
    if p.pos != p.bytes.len() {
        return Err(err_at(p.pos, "trailing characters"));
    }
    Ok(v)
}

impl Json {
    pub fn parse(text: &str) -> Result<Json, String> {
        parse(text)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_scalars_and_nesting() {
        let v = parse("{\"a\": [1, -2, 3.5, 1e2, true, null, \"x\"]}").unwrap();
        let a = v.get("a").unwrap().as_arr().unwrap();
        assert_eq!(a[0].as_i64(), Some(1));
        assert_eq!(a[1].as_i64(), Some(-2));
        assert_eq!(a[2], Json::Float(3.5));
        assert_eq!(a[3], Json::Float(100.0));
        assert_eq!(a[4].as_bool(), Some(true));
        assert_eq!(a[5], Json::Null);
        assert_eq!(a[6].as_str(), Some("x"));
    }

    #[test]
    fn parses_escapes() {
        let v = parse("\"a\\n\\u00e9\\ud83d\\ude00\\\"\"").unwrap();
        assert_eq!(v.as_str(), Some("a\n\u{e9}\u{1f600}\""));
    }

    #[test]
    fn rejects_trailing_garbage_with_offset() {
        let e = parse("{} x").unwrap_err();
        assert!(e.contains("byte 3"), "{}", e);
        assert!(parse("[1,]").is_err());
        assert!(parse("").is_err());
        assert!(parse("01").is_err());
    }

    #[test]
    fn prints_like_python_sorted_indent_two() {
        let v = Json::obj(vec![
            ("b", Json::arr(vec![Json::Int(1), Json::arr(vec![])])),
            ("a", Json::obj(vec![])),
            ("c", Json::str("\u{e9}\u{1f600}\n")),
        ]);
        let want = "{\n  \"a\": {},\n  \"b\": [\n    1,\n    []\n  ],\n  \"c\": \"\\u00e9\\ud83d\\ude00\\n\"\n}";
        assert_eq!(v.to_string_sorted(), want);
    }

    #[test]
    fn del_is_printed_raw() {
        assert_eq!(Json::str("\u{7f}").to_string_sorted(), "\"\u{7f}\"");
    }

    #[test]
    fn roundtrips() {
        let text = "{\n  \"k\": [\n    true,\n    null\n  ]\n}";
        assert_eq!(parse(text).unwrap().to_string_sorted(), text);
    }
}
