# The target of this computer, as gawinc calls it: linux-x64, linux-x86, linux-arm64 or linux-arm32. Empty for every other system.
# boot/bin/gawinc-<target> is the gawinc to start with here. Used by setup.sh and gawinc/build.sh (`. boot/this_computer.sh`).
gawin_target() {
    [ "$(uname -s)" = Linux ] || return 0
    local bits
    bits=$(getconf LONG_BIT 2>/dev/null || echo 64)            # a 32-bit system may run on a 64-bit kernel
    case "$(uname -m)" in
        x86_64|amd64)          if [ "$bits" = 32 ]; then echo linux-x86; else echo linux-x64; fi ;;
        i?86)                  echo linux-x86 ;;
        aarch64|arm64)         if [ "$bits" = 32 ]; then echo linux-arm32; else echo linux-arm64; fi ;;
        armv7*|armv8*|armhf)   echo linux-arm32 ;;
    esac
}
