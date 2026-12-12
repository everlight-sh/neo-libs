package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"io"
	"os"
	"strconv"
)

type event struct {
	Type     string
	Sequence int `json:"sequence_number"`
	Delta    string
	Response struct{ ID, Status string }
}

func check(ok bool) {
	if !ok {
		panic("invalid fixture")
	}
}
func main() {
	raw, e := io.ReadAll(os.Stdin)
	check(e == nil)
	rounds, e := strconv.Atoi(os.Args[1])
	check(e == nil)
	var out bytes.Buffer
	for i := 0; i < rounds; i++ {
		out.Reset()
		s := bufio.NewScanner(bytes.NewReader(raw))
		s.Buffer(make([]byte, 4096), 1048576)
		id := ""
		seq := -1
		done := false
		for s.Scan() {
			b := s.Bytes()
			if len(b) == 0 {
				continue
			}
			check(!done && bytes.HasPrefix(b, []byte("data: ")))
			var ev event
			check(json.Unmarshal(b[6:], &ev) == nil && ev.Sequence > seq)
			seq = ev.Sequence
			switch ev.Type {
			case "response.created":
				check(id == "" && ev.Response.ID != "")
				id = ev.Response.ID
			case "response.output_text.delta":
				check(id != "")
				out.WriteString(ev.Delta)
			case "response.completed":
				check(id != "" && id == ev.Response.ID && ev.Response.Status == "completed")
				done = true
			default:
				panic("unknown event")
			}
		}
		check(done && s.Err() == nil)
		n, e := os.Stdout.Write(out.Bytes())
		check(e == nil && n == out.Len())
	}
}
