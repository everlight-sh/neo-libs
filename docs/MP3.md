# MP3 in neo-audio

The `audio` package handles MPEG-1, MPEG-2 and MPEG-2.5 Layer III. The
implementation is pure Neo. PCM input and output are signed 16-bit
little-endian samples. Stereo uses alternating left and right samples.
Choose the actual PCM sample rate. The encoder does no resampling.

| Sample rates in Hz | Legal bitrate settings in kb/s for the entire stream |
|---|---|
| 32000, 44100, 48000 | 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320 |
| 8000, 11025, 12000, 16000, 22050, 24000 | 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160 |

## Files

Import `"pkg:audio" as a`. For short buffers call
`a::mp3_encode(pcm,44100,2,128,false)` and check the returned
`BytesResult`. Pass the encoded bytes to `a::mp3_decode(wire)` and check
`ok` before using `pcm`, `decoder.hz` and `decoder.channels`.
The convenience calls accept up to 1 MiB of PCM for encoding and 2 MiB
of compressed input with up to 16 MiB of PCM for decoding. For larger
files use the streaming calls.

Encoding a file prepends an Info or Xing frame with byte and frame
counts. A Neo extension records encoder delay and padding. Neo decodes
these files to the original sample count. Other players may retain the
padding. FFmpeg did so in our tests. Recognized LAME, Lavc and Lavf
delay records are also supported when the frame count is present.

## Streams

The [working CLI](../tests/mp3_stream.neo) shows partial reads and EOF.
Each call consumes the previous state. Keep the returned replacement.

1. Initialize `a::mp3_encoder(hz,channels,kbps,vbr)` with one or two
   channels. Set `vbr` to false for constant bitrate. In VBR mode the
   bitrate setting is a starting point. The encoder varies the frame
   bitrate using spectral activity. It gives no average bitrate guarantee.
2. Call `a::mp3_encode_feed(state,bytes,final)` with at most 1 MiB per
   call. Check `ok`, write `wire` and keep `encoder`. Invalid settings are
   reported on the first feed. Arbitrary byte boundaries are allowed,
   including a split PCM sample. The entire input must contain at least
   one complete sample per channel and end on a channel boundary.
3. Set `final` on the last chunk or send one empty final chunk. This
   flushes the overlap. For raw streaming, the output has 1,152 samples of
   initial delay per channel, then the audio, then frame-alignment padding.
   For a seekable file, prepend the successful `mp3_file_header(encoder)`
   result to the complete stream after finalization. This requires a
   stream smaller than 4 GiB. Never insert the header between chunks.
4. To decode, start with `a::mp3_decoder()` and call
   `a::mp3_decode_feed(state,bytes,final)` with up to 128 KiB per call.
   Check `ok`, use `pcm` and keep `decoder`. A successful feed can have
   empty output. The format is available when `decoder.hz` becomes positive.
   A final call detects incomplete headers, frames and declared frame counts.
5. Errors terminate the stream. Discard failed state and inspect
   `error.message`. Start a new state for the next stream.

## Scope and limits

- The decoder handles long, start, stop, short and mixed windows,
  Huffman escape codes, the bit reservoir, mono, stereo and joint stereo.
  It checks protected-frame CRCs, skips leading ID3v2 and trailing ID3v1,
  and recognizes Xing/Info. Automated interoperability covers LAME streams,
  including mid/side stereo. Rare intensity-stereo and mixed-block cases
  have limited independent coverage.
- Use complete Layer III streams from their beginning. Free-format
  bitrate, tag editing, APE trailers, random access, corrupted-stream
  resynchronization and changes of sample rate or channel count are
  unsupported. No damaged-frame concealment is attempted.
- The encoder uses long windows, independent channels and a per-granule
  gain search with no bit reservoir. Low bitrates and sudden transients can
  lose detail. There is no perceptual quality equivalence claim with LAME.
- The original `mp3_encode_mono48` and `mp3_decode_mono48` remain available
  for the old fixed profile. The new decoder also accepts its raw frames.

The [tests](../tests/test_mp3_stream.py) use external programs only as
independent peers. See the [benchmark and quality checks](../bench/mp3/README.md).
The [table generator](../tools/mp3_tables.py) derives the static Layer III
codebooks and band widths from [CC0 minimp3](https://github.com/lieff/minimp3/blob/4d4fc5c9cf7446eab24f14dde6e322891dc82135/minimp3.h).
It checks the input digest. Running it with that header produces the
table section starting with `private fn l3_tree()`.
