"""Fastest run-length encoder.

Reads the single line in /input/<id>.in (MAKEFUN_INPUT_DIR overrides the
directory) and writes its run-length encoding to /output/<id>.out
(MAKEFUN_OUTPUT_DIR overrides).  Every maximal run of one lowercase letter
becomes that letter followed by the run length in decimal: aaabbc -> a3b2c1.

Method: instead of walking run by run in Python, the whole line is loaded
as one big integer and every byte is processed in parallel (SWAR), so the
work is a few dozen C-level big-int operations over the input:

* d = x ^ (x >> 8) has byte i = letter[i] ^ letter[i-1], nonzero exactly
  at run starts.  Those bytes are <= 127, so adding 0x7f to each byte sets
  its top bit exactly where it is nonzero, with no carry between bytes.
  That gives s, a 0/1-per-byte mask of run starts, and m = s * 255, the
  same mask as 0x00/0xff bytes.
* g starts as a 0/1-per-byte mask of positions whose next letter is the
  same (run length at least 2 from there).  g & (g << 8) is the mask for
  "at least one longer", so iterating it and summing the masks into w
  counts every run length in parallel, capped at 11.  The loop stops as
  soon as no run is longer, so short-run inputs pay for few iterations.
* w is pre-offset by '1' - 1, so (w & m) is the digit byte of each run
  (0 elsewhere) and (x & m) is its letter byte.  Interleaving the two
  streams and deleting the zero bytes compacts them into the answer.
* Lengths 10 and 11 land in the digit stream as the single bytes ':'
  and ';', which a replace expands to two digits.  A ';' left over when
  the cap stopped the count means a run of 11 or more; those few runs
  are measured directly and patched in.
"""

import os


def _ones(n):
    """The integer 0x0101...01 with n bytes, built by doubling."""
    if n < 64:
        return int.from_bytes(b"\x01" * n, "big")
    c = 0x0101010101010101
    length = 8
    while length < n:
        step = length if length < n - length else n - length
        c = (c << (8 * step)) | (c if step == length else c >> (8 * (length - step)))
        length += step
    return c


def encode(data):
    """Return the run-length encoding of bytes `data` (lowercase letters)."""
    n = len(data)
    if n == 0:
        return b""
    x = int.from_bytes(data, "big")
    c01 = _ones(n)                            # 0x0101...01, one byte each
    c80 = c01 << 7                            # 0x8080...80
    d = x ^ (x >> 8)                          # nonzero byte at each run start
    s = ((d + (c80 - c01)) & c80) >> 7        # 1 at run starts, else 0
    m = s * 255                               # 0xff at run starts, else 0
    g = c01 ^ ((s << 8) & c01)                # 1 where the next letter matches
    g -= g & 1                                # the last letter has no next
    w = c01 * 49                              # '1' in every byte, plus counts
    cap = 1                                   # lengths in w are exact to cap
    exact = True
    if g:
        w += g
        cap = 2
        exact = False
        for k in range(2, 11):
            g_next = g & (g << 8)             # run at least k+1 long here
            if not g_next:
                cap = k
                exact = True
                break
            w += g_next
            g = g_next
            cap = k + 1
    digit_bytes = (w & m).to_bytes(n, "big")
    letter_bytes = (x & m).to_bytes(n, "big")
    out = bytearray(2 * n)
    out[0::2] = letter_bytes
    out[1::2] = digit_bytes
    result = out.translate(None, delete=b"\x00")
    # Exact lengths of 10 or 11 are the single bytes ':' and ';' so far.
    top = cap if exact else cap - 1
    for v in range(10, top + 1):
        result = result.replace(bytes([48 + v]), str(v).encode())
    if exact:
        return result
    # A ';' marker remains for each run of 11 or more letters.  Their start
    # positions are the ';' bytes of the digit stream, in the same order.
    long_starts = []
    pos = digit_bytes.find(b";")
    while pos != -1:
        long_starts.append(pos)
        pos = digit_bytes.find(b";", pos + 1)
    pieces = []
    prev = 0
    pos = result.find(b";")
    index = 0
    while pos != -1:
        ch = bytes([result[pos - 1]])
        start = long_starts[index]
        index += 1
        end = start + cap
        chunk = cap
        pat = ch * chunk
        while data.startswith(pat, end):
            end += chunk
            chunk += chunk
            pat += pat
        step = 1 << (chunk.bit_length() - 1)
        while step:
            if data.startswith(ch * step, end):
                end += step
            step //= 2
        pieces.append(result[prev:pos])
        pieces.append(str(end - start).encode())
        prev = pos + 1
        pos = result.find(b";", pos + 1)
    pieces.append(result[prev:])
    return b"".join(pieces)


def main():
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR") or "/input"
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    name = os.listdir(in_dir)[0]
    fd = os.open(in_dir + "/" + name, os.O_RDONLY)
    data = os.read(fd, 1000000)
    os.close(fd)
    data = data.rstrip(b"\r\n")
    out_name = name[:-3] + ".out" if name.endswith(".in") else name + ".out"
    fd = os.open(out_dir + "/" + out_name,
                 os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
    os.write(fd, encode(data))
    os.close(fd)


main()
