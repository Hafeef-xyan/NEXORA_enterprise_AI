import { wavFrom } from "./recorder";

it("writes the plain WAV the server reads", async () => {
  const wav = wavFrom(new Float32Array([0, 1, -1, 2]));
  // jsdom's Blob has no arrayBuffer().
  const view = await new Promise<DataView>((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(new DataView(reader.result as ArrayBuffer));
    reader.readAsArrayBuffer(wav);
  });
  const text = (at: number) =>
    String.fromCharCode(...[0, 1, 2, 3].map((offset) => view.getUint8(at + offset)));
  expect([text(0), text(8), text(12), text(36)]).toEqual(["RIFF", "WAVE", "fmt ", "data"]);
  expect(view.byteLength).toBe(44 + 8);
  expect([view.getUint16(22, true), view.getUint32(24, true), view.getUint16(34, true)]).toEqual([
    1, 16_000, 16,
  ]);
  // Too loud is cut, never wrapped around.
  expect([0, 2, 4, 6].map((offset) => view.getInt16(44 + offset, true))).toEqual([
    0, 32767, -32768, 32767,
  ]);
});
