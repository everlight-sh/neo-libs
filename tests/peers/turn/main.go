// A TURN server for tests, built on github.com/pion/turn: turnpeer PORT, user "neo", password "secret", realm "neo.example".
package main

import (
	"fmt"
	"net"
	"os"
	"time"

	"github.com/pion/turn/v5"
)

func main() {
	conn, err := net.ListenPacket("udp4", "127.0.0.1:"+os.Args[1])
	if err != nil {
		panic(err)
	}
	key := turn.GenerateAuthKey("neo", "neo.example", "secret")
	server, err := turn.NewServer(turn.ServerConfig{
		Realm: "neo.example",
		AuthHandler: func(ra *turn.RequestAttributes) (string, []byte, bool) {
			if ra.Username == "neo" {
				return ra.Username, key, true
			}
			return "", nil, false
		},
		PacketConnConfigs: []turn.PacketConnConfig{{PacketConn: conn, RelayAddressGenerator: &turn.RelayAddressGeneratorStatic{RelayAddress: net.ParseIP("127.0.0.1"), Address: "127.0.0.1"}}},
	})
	if err != nil {
		panic(err)
	}
	fmt.Println("listening")
	time.Sleep(20 * time.Second)
	server.Close()
}
