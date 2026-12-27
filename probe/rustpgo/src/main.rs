// Code of a few public crates, run enough to leave counters in the profile.
use std::hint::black_box;
use unicode_segmentation::UnicodeSegmentation;

#[derive(serde::Serialize, serde::Deserialize, Debug)]
enum Node {
    Leaf { name: String, weight: f64, tags: Vec<u32> },
    Branch(Vec<Node>),
}

fn tree(depth: u32) -> Node {
    if depth == 0 {
        Node::Leaf { name: "leaf".into(), weight: 1.5, tags: vec![1, 2, 3] }
    } else {
        Node::Branch((0..3).map(|_| tree(depth - 1)).collect())
    }
}

const SHADER: &str = "
struct U { m: mat4x4<f32>, k: f32 };
@group(0) @binding(0) var<uniform> u: U;
@vertex fn vs(@location(0) p: vec3<f32>) -> @builtin(position) vec4<f32> {
    var q = vec4<f32>(p, 1.0);
    for (var i = 0; i < 4; i = i + 1) { q = u.m * q * u.k; }
    return q;
}
@fragment fn fs() -> @location(0) vec4<f32> { return vec4<f32>(1.0, 0.0, 0.0, 1.0); }
";

const CSS: &str = "a.b > c[d=\"e\"]:hover { margin: 1px 2em 3% calc(4px + 5%); color: #abc; } @media (width > 1px) { x {} }";

fn main() {
    let mut total = 0usize;
    for _ in 0..50 {
        let module = naga::front::wgsl::parse_str(black_box(SHADER)).expect("wgsl");
        naga::valid::Validator::new(naga::valid::ValidationFlags::all(), naga::valid::Capabilities::all())
            .validate(&module)
            .expect("valid");
        total += module.functions.len() + module.entry_points.len();

        let text = ron::to_string(&tree(4)).expect("ron out");
        let back: Node = ron::from_str(&text).expect("ron in");
        let json = serde_json::to_string(&back).expect("json out");
        let again: Node = serde_json::from_str(&json).expect("json in");
        total += format!("{again:?}").len();

        let mut input = cssparser::ParserInput::new(black_box(CSS));
        let mut parser = cssparser::Parser::new(&mut input);
        while parser.next().is_ok() {
            total += 1;
        }

        let re = regex::Regex::new(r"(\d+)(px|em|%)|[a-z]+\b").expect("regex");
        total += re.find_iter(CSS).count();
        total += CSS.unicode_words().count() + CSS.graphemes(true).count();
    }
    println!("{total}");
}
