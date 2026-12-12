package main

import (
	"bytes"
	"encoding/binary"
	"fmt"
	"github.com/gorilla/websocket"
	"os"
	"strconv"
	"sync"
	"time"
)

func must(x string) int {
	n, err := strconv.Atoi(x)
	if err != nil {
		panic(err)
	}
	return n
}
func main() {
	port := os.Args[1]
	clients := must(os.Args[2])
	size := must(os.Args[3])
	duration := time.Duration(must(os.Args[4])) * time.Millisecond
	var ready sync.WaitGroup
	ready.Add(clients)
	start := make(chan struct{})
	counts := make(chan int, clients)
	var until time.Time
	for i := 0; i < clients; i++ {
		go func(id int) {
			c, _, e := websocket.DefaultDialer.Dial("ws://127.0.0.1:"+port+"/", nil)
			if e != nil {
				panic(e)
			}
			defer c.Close()
			b := make([]byte, size)
			for i := range b {
				b[i] = byte(i + id)
			}
			echo := func(seq int) {
				binary.LittleEndian.PutUint64(b, uint64(seq))
				b[8] = byte(id)
				if e := c.WriteMessage(websocket.BinaryMessage, b); e != nil {
					panic(e)
				}
				kind, rx, e := c.ReadMessage()
				if e != nil || kind != websocket.BinaryMessage || !bytes.Equal(rx, b) {
					panic(fmt.Sprintf("echo failure %v %v %d", kind, e, len(rx)))
				}
			}
			for k := 0; k < 100; k++ {
				echo(k)
			}
			ready.Done()
			<-start
			n := 0
			for time.Now().Before(until) {
				echo(n + 100)
				n++
			}
			counts <- n
		}(i)
	}
	ready.Wait()
	begin := time.Now()
	until = begin.Add(duration)
	close(start)
	total := 0
	for i := 0; i < clients; i++ {
		n := <-counts
		if n == 0 {
			panic("starved client")
		}
		total += n
	}
	fmt.Printf("%.4f\n", float64(total)/time.Since(begin).Seconds())
}
