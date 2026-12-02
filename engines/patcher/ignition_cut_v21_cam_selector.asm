; Positive crank acquisition. The pin branch samples P2.13 at state four.
; JB leaves the incoming width and ownership flags available on either arm.
base 0x6520
        cmp 0xFF1C,0xFDD8
        mov r8,0xF68C
        jb 0xFFC0.13,high
        jmpr cc_ULE,native_low
        jb 0xFD00.4,native_low
        movbz r6,0xFCA4
        and r6,#7
        jmpr cc_NE,native_low
; Both histories reach the sync flag, CC13IC and CCM6 at their factory states.
eligible:
        bset 0xFD5E.8
        movb 0xFF92,#0
        bfldl 0xFF58,#0,#0xF0
        jb 0xFD00.15,inhibited
        scxt r6,0xFABE
        jb r6.0,bank_0e
        bfldl 0xFF52,#0,#0x0F
        bfldl 0xFF54,#0,#0xFF
        scxt PSW,#0xF000
        add r8,0xFE52
        mov 0xFE80,r8
        mov 0xFE88,r8
        mov 0xFE8A,r8
        bfldl 0xFFC0,#0xC0,#0x31
        bfldl 0xFF52,#0x0D,#0x0F
        bfldl 0xFF54,#0xDD,#0xFF
        mov r6,r8
        calls 0x0079E4
        jmpr cc_UC,finish
bank_0e:
        bfldh 0xFF52,#0xFF,#0
        bfldl 0xFF52,#0,#0xF0
        scxt PSW,#0xF000
        add r8,0xFE52
        mov 0xFE82,r8
        mov 0xFE84,r8
        mov 0xFE86,r8
        bfldl 0xFFC0,#0xC0,#0x0E
        bfldh 0xFF52,#0xFF,#0xDD
        bfldl 0xFF52,#0xD0,#0xF0
        mov r6,r8
        calls 0x0079CA
finish:
        pop PSW
        pop r6
        callr history
        mov r6,r8
to_end:
        mov r8,#0x45AE
        jmpa cc_UC,0x463A
high:
        jb 0xFD00.4,native_high
        jmpr cc_ULE,native_high
        movbz r6,0xFCA4
        and r6,#7
        cmp r6,#7
        jmpr cc_EQ,eligible
native_high:
        mov r6,#1
        jmpr cc_UC,native
native_low:
        mov r6,#0
native:
        callr history
        mov r8,#0x45AE
        jmpa cc_UC,0x45BC
inhibited:
        callr history
        andb RL6,#0x0F
        jmpr cc_UC,to_end
; CC15 and foreground share this history. Keep the bit sampled on entry.
history:
        bmov PSW.1,r6.0
        movbz r6,0xFCA4
        addc r6,r6
        movb 0xFCA4,RL6
        ret
