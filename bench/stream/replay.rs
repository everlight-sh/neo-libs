use serde::Deserialize;
use std::io::{self, BufRead, BufReader, Read, Write};
#[derive(Deserialize, Default)]
struct Response {
    id: String,
    #[serde(default)]
    status: String,
}
#[derive(Deserialize)]
struct Event {
    r#type: String,
    sequence_number: i64,
    #[serde(default)]
    delta: String,
    #[serde(default)]
    response: Response,
}
fn main() {
    let n = std::env::args().nth(1).unwrap().parse::<usize>().unwrap();
    let mut data = Vec::new();
    io::stdin().read_to_end(&mut data).unwrap();
    let mut text = String::new();
    for _ in 0..n {
        text.clear();
        let mut id = String::new();
        let mut seq = -1;
        let mut done = false;
        let mut input = BufReader::with_capacity(4096, data.as_slice());
        let mut line = String::new();
        loop {
            line.clear();
            if input.read_line(&mut line).unwrap() == 0 {
                break;
            }
            if line == "\n" {
                continue;
            }
            let e: Event = serde_json::from_str(line.strip_prefix("data: ").unwrap()).unwrap();
            assert!(!done && e.sequence_number > seq);
            seq = e.sequence_number;
            match e.r#type.as_str() {
                "response.created" => {
                    assert!(id.is_empty() && !e.response.id.is_empty());
                    id = e.response.id
                }
                "response.output_text.delta" => {
                    assert!(!id.is_empty());
                    text.push_str(&e.delta)
                }
                "response.completed" => {
                    assert!(
                        !id.is_empty() && e.response.id == id && e.response.status == "completed"
                    );
                    done = true
                }
                _ => panic!("invalid fixture"),
            }
        }
        assert!(done);
        io::stdout().write_all(text.as_bytes()).unwrap();
    }
}
