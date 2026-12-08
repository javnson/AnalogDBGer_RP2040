// CCS 12 Scripting Console. Load this file after selecting C28xx_CPU1.
// Set firImage to the absolute path of build/fir/fir.out before loading.
if (!activeDS || !activeDS.target.isConnected()) throw Error("Select the connected C28xx_CPU1");
activeDS.target.halt();
if (Number(activeDS.memory.readData(1, 0x5d008, 32)) !== 0x72580) throw Error("Wrong target");
activeDS.memory.loadProgram(firImage);
activeDS.memory.verifyProgram(firImage);
activeDS.target.restart();
activeDS.target.runAsynch();
java.lang.Thread.sleep(600);
activeDS.target.halt();
if (Number(activeDS.expression.evaluate("pass")) !== 512 ||
    Number(activeDS.expression.evaluate("fail")) !== 0) throw Error("FIR did not pass");
