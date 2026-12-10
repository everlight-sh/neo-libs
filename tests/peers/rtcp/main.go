// Prints reference RTCP packets as hex, made with github.com/pion/rtcp, for tests/test_rtcp.py.
package main

import (
	"encoding/hex"
	"fmt"

	"github.com/pion/rtcp"
)

func show(name string, p ...rtcp.Packet) {
	raw, err := rtcp.Marshal(p)
	if err != nil {
		panic(err)
	}
	fmt.Println(name, hex.EncodeToString(raw))
}

func main() {
	a := rtcp.ReceptionReport{SSRC: 0x11223344, FractionLost: 37, TotalLost: 1234, LastSequenceNumber: 0x00021a2b, Jitter: 77, LastSenderReport: 0xa1b2c3d4, Delay: 65536}
	b := rtcp.ReceptionReport{SSRC: 0xfedcba98, FractionLost: 0, TotalLost: 0, LastSequenceNumber: 7, Jitter: 0, LastSenderReport: 0, Delay: 0}
	sr := &rtcp.SenderReport{SSRC: 0x902f9e2e, NTPTime: 0xda8bd1fcdddda05a, RTPTime: 0xaaf4edd5, PacketCount: 1, OctetCount: 2, Reports: []rtcp.ReceptionReport{a, b}}
	rr := &rtcp.ReceiverReport{SSRC: 0x01020304, Reports: []rtcp.ReceptionReport{a}}
	sdes := rtcp.NewCNAMESourceDescription(0x902f9e2e, "neo@example")
	bye := &rtcp.Goodbye{Sources: []uint32{0x902f9e2e}, Reason: "done"}
	nack := &rtcp.TransportLayerNack{SenderSSRC: 0x01020304, MediaSSRC: 0x902f9e2e, Nacks: rtcp.NackPairsFromSequenceNumbers([]uint16{100, 101, 105, 116, 117, 300, 65535, 0, 3})}
	pli := &rtcp.PictureLossIndication{SenderSSRC: 0x01020304, MediaSSRC: 0x902f9e2e}
	fir := &rtcp.FullIntraRequest{SenderSSRC: 0x01020304, MediaSSRC: 0, FIR: []rtcp.FIREntry{{SSRC: 0x902f9e2e, SequenceNumber: 9}}}
	remb := &rtcp.ReceiverEstimatedMaximumBitrate{SenderSSRC: 0x01020304, Bitrate: 8927168, SSRCs: []uint32{0x902f9e2e, 0x11223344}}
	show("sr", sr)
	show("rr", rr)
	show("sdes", sdes)
	show("bye", bye)
	show("nack", nack)
	show("pli", pli)
	show("fir", fir)
	show("remb", remb)
	show("compound", sr, sdes, nack, remb, bye)
}
