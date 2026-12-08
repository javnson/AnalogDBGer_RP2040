const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");

const directory = fs.mkdtempSync(path.join(os.tmpdir(), "c28x-reference-"));
const config = path.join(directory, "reference.ccxml");
const gelPath = path.join(__dirname, "reference.gel").replaceAll("\\", "/")
    .replaceAll("&", "&amp;").replaceAll('"', "&quot;").replaceAll("<", "&lt;");
const template = fs.readFileSync(path.join(__dirname, "reference.ccxml.in"), "utf8");
fs.writeFileSync(config, template.replace("__REFERENCE_GEL__", () => gelPath));

const ds = initScripting();
ds.setScriptingTimeout(20000);
const log = message => console.log(new Date().toISOString(), message);
const pause = () => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 220);
let cpu;
let resume = false;
try {
    ds.configure(config);
    cpu = ds.openSession(/C28xx_CPU1$/);
    if (Number(cpu.expressions.evaluate("ProbeReferenceCheck()")) !== 280039)
        throw new Error("Reference GEL verification failed");
    cpu.settings.set("HaltOnConnect", false);
    log("Connect with HaltOnConnect=false");
    cpu.target.connect();
    const halted = cpu.target.isHalted();
    log("Connected, halted=" + halted);
    if (!halted) {
        cpu.target.halt();
        resume = true;
    }
    pause();
    log("PC=0x" + cpu.registers.read("PC").toString(16));
    for (const [name, address, width] of [
        ["PARTIDL", 0x5d008, 32], ["PARTIDH", 0x5d00a, 32], ["REVID", 0x5d00c, 16]
    ]) {
        pause();
        const [value] = cpu.memory.read(address, 1, width);
        log(name + " @ 0x" + address.toString(16) + " = 0x" + value.toString(16));
    }
} finally {
    try {
        if (cpu && cpu.target.isConnected()) {
            if (resume) cpu.target.run(false);
            log("Before disconnect, halted=" + cpu.target.isHalted());
            cpu.target.disconnect();
        }
    } finally {
        try { ds.shutdown(); }
        finally { fs.rmSync(directory, {recursive: true, force: true}); }
    }
}
