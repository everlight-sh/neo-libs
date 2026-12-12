package main

import (
	"github.com/gorilla/websocket"
	"log"
	"net/http"
	"os"
)

func main() {
	u := websocket.Upgrader{ReadBufferSize: 16384, WriteBufferSize: 16384}
	http.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		c, e := u.Upgrade(w, r, nil)
		if e != nil {
			return
		}
		defer c.Close()
		for {
			kind, b, e := c.ReadMessage()
			if e != nil {
				return
			}
			if c.WriteMessage(kind, b) != nil {
				return
			}
		}
	})
	log.Fatal(http.ListenAndServe("127.0.0.1:"+os.Args[1], nil))
}
