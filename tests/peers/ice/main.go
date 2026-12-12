// An ICE agent for tests, built on github.com/pion/ice: icepeer ROLE OWN_PORT REMOTE_PORT.
// It connects to an agent on 127.0.0.1:REMOTE_PORT, sends a line over the chosen pair and prints the one it gets.
package main

import (
	"context"
	"fmt"
	"os"
	"strconv"
	"time"

	"github.com/pion/ice/v4"
)

func main() {
	controlling := os.Args[1] == "controlling"
	own, _ := strconv.Atoi(os.Args[2])
	remote := os.Args[3]
	ufrag, pwd, rufrag, rpwd := "ctld", "controlledpassword0123456789", "ctlg", "controllingpassword012345678"
	if controlling {
		ufrag, pwd, rufrag, rpwd = rufrag, rpwd, ufrag, pwd
	}
	agent, err := ice.NewAgent(&ice.AgentConfig{NetworkTypes: []ice.NetworkType{ice.NetworkTypeUDP4}, CandidateTypes: []ice.CandidateType{ice.CandidateTypeHost}, PortMin: uint16(own), PortMax: uint16(own),
		LocalUfrag: ufrag, LocalPwd: pwd, IncludeLoopback: true, MulticastDNSMode: ice.MulticastDNSModeDisabled, InterfaceFilter: func(name string) bool { return name == "lo" || name == "lo0" }})
	if err != nil {
		panic(err)
	}
	defer agent.Close()
	agent.OnCandidate(func(c ice.Candidate) {})
	agent.OnConnectionStateChange(func(s ice.ConnectionState) { fmt.Println("state", s) })
	if err := agent.GatherCandidates(); err != nil {
		panic(err)
	}
	cand, err := ice.UnmarshalCandidate("candidate:1 1 udp 2130706431 127.0.0.1 " + remote + " typ host")
	if err != nil {
		panic(err)
	}
	if err := agent.AddRemoteCandidate(cand); err != nil {
		panic(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 12*time.Second)
	defer cancel()
	var conn *ice.Conn
	if controlling {
		conn, err = agent.Dial(ctx, rufrag, rpwd)
	} else {
		conn, err = agent.Accept(ctx, rufrag, rpwd)
	}
	if err != nil {
		fmt.Println("failed", err)
		os.Exit(1)
	}
	conn.Write([]byte("hello from pion"))
	buf := make([]byte, 1500)
	conn.SetReadDeadline(time.Now().Add(5 * time.Second))
	n, err := conn.Read(buf)
	fmt.Printf("heard [%s]\n", buf[:max(n, 0)])
	time.Sleep(300 * time.Millisecond)
}
