# Gawin Source Code Information

## The 4 Big Sources

* The **Gawin Compiler Project**
* The **Gawin Runtime Project**
* The **Gawin Standard Library Project**
* The **Gawin Toolchain**

---

## Gawin Compiler Project

The **Gawin Compiler Project** includes all sources that were used to make the Gawin Compiler. Those include:

* The **Lexer**
* The **Parser**
* The **Analysis**
* The **Codegen**
* The **SRC-Analyser**
* The **Style Guide Enforcer**
* The **Visibility Checker**

---

## Gawin Runtime Project

The **Gawin Runtime Project** is the Gawin Runtime (GRT), written in Gawin itself. It is in [std/grt](../std/grt):

* The **runtime:** [Grt.gw](../std/grt/Grt.gw) (memory, strings, printing), [Threads.gw](../std/grt/Threads.gw)
* **Numbers that the processor has no instructions for:** [Rt32.gw](../std/grt/Rt32.gw), [Rt128.gw](../std/grt/Rt128.gw), [Quad.gw](../std/grt/Quad.gw)
* The part for each **system:** [windows](../std/grt/windows), [linux](../std/grt/linux), [browser](../std/grt/browser), [none](../std/grt/none)

---

## Gawin Standard Library Project

---

## Gawin Toolchain

The **Gawin Toolchain** includes all sources that were used to make the Gawin Toolchain. Those include:

* The [Timer Utility](../src_exec/timer.gw)