// Minimal zero-dependency synchronous RFC 1951 raw-deflate encoder & decoder
// for compact stateless share URLs (`?s=z.<base64url>`).

const FIXED_LIT_LEN_LENGTHS = new Uint8Array(288);
for (let i = 0; i <= 143; i += 1) FIXED_LIT_LEN_LENGTHS[i] = 8;
for (let i = 144; i <= 255; i += 1) FIXED_LIT_LEN_LENGTHS[i] = 9;
for (let i = 256; i <= 279; i += 1) FIXED_LIT_LEN_LENGTHS[i] = 7;
for (let i = 280; i <= 287; i += 1) FIXED_LIT_LEN_LENGTHS[i] = 8;

const FIXED_DIST_LENGTHS = new Uint8Array(32).fill(5);

const LENGTH_BASE = new Uint16Array([
  3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131,
  163, 195, 227, 258,
]);
const LENGTH_EXTRA = new Uint8Array([
  0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0,
]);

const DIST_BASE = new Uint16Array([
  1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049,
  3073, 4097, 6145, 8193, 12289, 16385, 24577,
]);
const DIST_EXTRA = new Uint8Array([
  0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13,
  13,
]);

const CODE_LENGTH_ORDER = new Uint8Array([
  16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15,
]);

function reverseBits(code: number, length: number): number {
  let out = 0;
  for (let i = 0; i < length; i += 1) {
    out = (out << 1) | (code & 1);
    code >>>= 1;
  }
  return out;
}

class BitWriter {
  private readonly out: number[] = [];
  private acc = 0;
  private bits = 0;

  writeBits(value: number, count: number): void {
    this.acc |= value << this.bits;
    this.bits += count;
    while (this.bits >= 8) {
      this.out.push(this.acc & 0xff);
      this.acc >>>= 8;
      this.bits -= 8;
    }
  }

  finish(): Uint8Array {
    if (this.bits > 0) {
      this.out.push(this.acc & 0xff);
      this.acc = 0;
      this.bits = 0;
    }
    return new Uint8Array(this.out);
  }
}

function writeFixedLiteral(writer: BitWriter, symbol: number): void {
  if (symbol <= 143) {
    writer.writeBits(reverseBits(0x30 + symbol, 8), 8);
  } else if (symbol <= 255) {
    writer.writeBits(reverseBits(0x190 + (symbol - 144), 9), 9);
  } else if (symbol <= 279) {
    writer.writeBits(reverseBits(symbol - 256, 7), 7);
  } else {
    writer.writeBits(reverseBits(0xc0 + (symbol - 280), 8), 8);
  }
}

function writeMatch(writer: BitWriter, length: number, distance: number): void {
  let lenIdx = 0;
  for (let i = LENGTH_BASE.length - 1; i >= 0; i -= 1) {
    if (length >= LENGTH_BASE[i]!) {
      lenIdx = i;
      break;
    }
  }
  writeFixedLiteral(writer, 257 + lenIdx);
  const lExtra = LENGTH_EXTRA[lenIdx]!;
  if (lExtra > 0) {
    writer.writeBits(length - LENGTH_BASE[lenIdx]!, lExtra);
  }

  let distIdx = 0;
  for (let i = DIST_BASE.length - 1; i >= 0; i -= 1) {
    if (distance >= DIST_BASE[i]!) {
      distIdx = i;
      break;
    }
  }
  writer.writeBits(reverseBits(distIdx, 5), 5);
  const dExtra = DIST_EXTRA[distIdx]!;
  if (dExtra > 0) {
    writer.writeBits(distance - DIST_BASE[distIdx]!, dExtra);
  }
}

/** Compress `input` as an RFC 1951 raw-deflate stream using LZ77 + fixed Huffman codes. */
export function deflateRaw(input: Uint8Array): Uint8Array {
  const writer = new BitWriter();
  // BFINAL=1, BTYPE=01 (fixed Huffman)
  writer.writeBits(0b011, 3);

  const hashSize = 1 << 14;
  const hashMask = hashSize - 1;
  const head = new Int32Array(hashSize).fill(-1);
  const prev = new Int32Array(input.length).fill(-1);
  const maxWindow = 32_768;
  const maxMatch = 258;
  const maxChain = 24;

  const hash3 = (pos: number): number =>
    (((input[pos]! << 10) ^ (input[pos + 1]! << 5) ^ input[pos + 2]!) & hashMask) >>> 0;

  let i = 0;
  while (i < input.length) {
    let bestLen = 0;
    let bestDist = 0;

    if (i + 3 <= input.length) {
      const h = hash3(i);
      let candidate = head[h]!;
      prev[i] = candidate;
      head[h] = i;

      let steps = 0;
      while (candidate >= 0 && i - candidate <= maxWindow && steps < maxChain) {
        const limit = Math.min(maxMatch, input.length - i);
        let len = 0;
        while (len < limit && input[candidate + len] === input[i + len]) {
          len += 1;
        }
        if (len > bestLen && len >= 3) {
          bestLen = len;
          bestDist = i - candidate;
          if (len === maxMatch) break;
        }
        candidate = prev[candidate]!;
        steps += 1;
      }
    }

    if (bestLen >= 3) {
      writeMatch(writer, bestLen, bestDist);
      for (let k = 1; k < bestLen; k += 1) {
        const p = i + k;
        if (p + 3 <= input.length) {
          const h = hash3(p);
          prev[p] = head[h]!;
          head[h] = p;
        }
      }
      i += bestLen;
    } else {
      writeFixedLiteral(writer, input[i]!);
      i += 1;
    }
  }

  writeFixedLiteral(writer, 256); // end-of-block
  return writer.finish();
}

interface HuffmanTable {
  counts: Int32Array;
  symbols: Uint16Array;
  maxBits: number;
}

function buildHuffman(lengths: Uint8Array): HuffmanTable | null {
  let maxBits = 0;
  for (let i = 0; i < lengths.length; i += 1) {
    if (lengths[i]! > 15) return null;
    if (lengths[i]! > maxBits) maxBits = lengths[i]!;
  }
  const counts = new Int32Array(16);
  for (let i = 0; i < lengths.length; i += 1) {
    const len = lengths[i]!;
    if (len > 0) counts[len] = counts[len]! + 1;
  }
  if (maxBits === 0) {
    return { counts, symbols: new Uint16Array(0), maxBits: 0 };
  }
  let left = 1;
  for (let b = 1; b <= maxBits; b += 1) {
    left = (left << 1) - counts[b]!;
    if (left < 0) return null;
  }
  const offsets = new Int32Array(16);
  for (let b = 1; b < 15; b += 1) {
    offsets[b + 1] = offsets[b]! + counts[b]!;
  }
  const symbols = new Uint16Array(offsets[15]! + counts[15]!);
  for (let sym = 0; sym < lengths.length; sym += 1) {
    const len = lengths[sym]!;
    if (len > 0) {
      symbols[offsets[len]!] = sym;
      offsets[len] = offsets[len]! + 1;
    }
  }
  return { counts, symbols, maxBits };
}

class BitReader {
  private bytePos = 0;
  private bitBuf = 0;
  private bitCount = 0;

  constructor(private readonly data: Uint8Array) {}

  readBits(count: number): number | null {
    while (this.bitCount < count) {
      if (this.bytePos >= this.data.length) return null;
      this.bitBuf |= this.data[this.bytePos]! << this.bitCount;
      this.bytePos += 1;
      this.bitCount += 8;
    }
    const mask = count === 0 ? 0 : (1 << count) - 1;
    const val = this.bitBuf & mask;
    this.bitBuf >>>= count;
    this.bitCount -= count;
    return val;
  }

  alignToByte(): void {
    const drop = this.bitCount & 7;
    if (drop > 0) {
      this.bitBuf >>>= drop;
      this.bitCount -= drop;
    }
  }

  readByte(): number | null {
    return this.readBits(8);
  }

  decodeSymbol(table: HuffmanTable): number | null {
    let code = 0;
    let first = 0;
    let index = 0;
    for (let len = 1; len <= table.maxBits; len += 1) {
      const bit = this.readBits(1);
      if (bit === null) return null;
      code |= bit;
      const count = table.counts[len]!;
      if (code - count < first) {
        return table.symbols[index + (code - first)]!;
      }
      index += count;
      first = (first + count) << 1;
      code <<= 1;
    }
    return null;
  }
}

const FIXED_LIT_LEN_TABLE = buildHuffman(FIXED_LIT_LEN_LENGTHS)!;
const FIXED_DIST_TABLE = buildHuffman(FIXED_DIST_LENGTHS)!;

function readDynamicTables(
  reader: BitReader,
): { litLen: HuffmanTable; dist: HuffmanTable } | null {
  const hlitRaw = reader.readBits(5);
  const hdistRaw = reader.readBits(5);
  const hclenRaw = reader.readBits(4);
  if (hlitRaw === null || hdistRaw === null || hclenRaw === null) return null;
  const nlen = hlitRaw + 257;
  const ndist = hdistRaw + 1;
  const ncode = hclenRaw + 4;
  if (nlen > 286 || ndist > 30) return null;

  const codeLengths = new Uint8Array(19);
  for (let i = 0; i < ncode; i += 1) {
    const v = reader.readBits(3);
    if (v === null) return null;
    codeLengths[CODE_LENGTH_ORDER[i]!] = v;
  }
  const codeTable = buildHuffman(codeLengths);
  if (!codeTable || codeTable.maxBits === 0) return null;

  const lengths = new Uint8Array(nlen + ndist);
  let idx = 0;
  while (idx < nlen + ndist) {
    const sym = reader.decodeSymbol(codeTable);
    if (sym === null) return null;
    if (sym < 16) {
      lengths[idx] = sym;
      idx += 1;
    } else {
      let repeatLen = 0;
      let repeatVal = 0;
      if (sym === 16) {
        if (idx === 0) return null;
        const extra = reader.readBits(2);
        if (extra === null) return null;
        repeatVal = lengths[idx - 1]!;
        repeatLen = 3 + extra;
      } else if (sym === 17) {
        const extra = reader.readBits(3);
        if (extra === null) return null;
        repeatLen = 3 + extra;
      } else {
        const extra = reader.readBits(7);
        if (extra === null) return null;
        repeatLen = 11 + extra;
      }
      if (idx + repeatLen > nlen + ndist) return null;
      lengths.fill(repeatVal, idx, idx + repeatLen);
      idx += repeatLen;
    }
  }

  const litLen = buildHuffman(lengths.subarray(0, nlen));
  const dist = buildHuffman(lengths.subarray(nlen));
  if (!litLen || !dist || litLen.maxBits === 0) return null;
  return { litLen, dist };
}

/**
 * Inflate an RFC 1951 raw-deflate stream (stored, fixed, and dynamic Huffman blocks).
 * Returns `null` if the stream is malformed or expands past `maxOutputBytes`.
 */
export function inflateRaw(input: Uint8Array, maxOutputBytes: number): Uint8Array | null {
  const reader = new BitReader(input);
  const out: number[] = [];

  for (;;) {
    const bfinal = reader.readBits(1);
    const btype = reader.readBits(2);
    if (bfinal === null || btype === null) return null;

    if (btype === 0) {
      reader.alignToByte();
      const l0 = reader.readByte();
      const l1 = reader.readByte();
      const n0 = reader.readByte();
      const n1 = reader.readByte();
      if (l0 === null || l1 === null || n0 === null || n1 === null) return null;
      const len = l0 | (l1 << 8);
      const nlen = n0 | (n1 << 8);
      if ((len ^ nlen) !== 0xffff || out.length + len > maxOutputBytes) return null;
      for (let i = 0; i < len; i += 1) {
        const b = reader.readByte();
        if (b === null) return null;
        out.push(b);
      }
    } else if (btype === 1 || btype === 2) {
      const tables =
        btype === 1
          ? { litLen: FIXED_LIT_LEN_TABLE, dist: FIXED_DIST_TABLE }
          : readDynamicTables(reader);
      if (!tables) return null;

      for (;;) {
        const sym = reader.decodeSymbol(tables.litLen);
        if (sym === null) return null;
        if (sym < 256) {
          if (out.length >= maxOutputBytes) return null;
          out.push(sym);
        } else if (sym === 256) {
          break;
        } else if (sym <= 285) {
          const lenIdx = sym - 257;
          const extraLenBits = LENGTH_EXTRA[lenIdx]!;
          const extraLen = extraLenBits > 0 ? reader.readBits(extraLenBits) : 0;
          if (extraLen === null) return null;
          const length = LENGTH_BASE[lenIdx]! + extraLen;

          const distSym = reader.decodeSymbol(tables.dist);
          if (distSym === null || distSym > 29) return null;
          const extraDistBits = DIST_EXTRA[distSym]!;
          const extraDist = extraDistBits > 0 ? reader.readBits(extraDistBits) : 0;
          if (extraDist === null) return null;
          const distance = DIST_BASE[distSym]! + extraDist;
          if (distance > out.length || out.length + length > maxOutputBytes) return null;

          for (let i = 0; i < length; i += 1) {
            out.push(out[out.length - distance]!);
          }
        } else {
          return null;
        }
      }
    } else {
      return null;
    }

    if (bfinal === 1) break;
  }

  return new Uint8Array(out);
}
