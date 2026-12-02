; First crank synchronization acquisition, shown for MS41.2/.3.
; R5 will receive the native period at every exit, so it can test width first.
base 0x66D0
        orb 0xFABE,0xFF1E
        jb 0xFFC0.13,bank_31
        bfldh 0xFF52,#0xFF,#0
        bfldl 0xFF52,#0,#0xF0
        scxt PSW,#0xF000
        add r5,0xFE52
        mov 0xFE82,r5
        mov 0xFE84,r5
        mov 0xFE86,r5
        bfldl 0xFFC0,#0xC0,#0x0E
        bfldh 0xFF52,#0xFF,#0xDD
        bfldl 0xFF52,#0xD0,#0xF0
        push r6
        mov r6,r5
        calls 0x0079CA
        mov r6,r5
        jmpr cc_UC,finish
bank_31:
        bfldl 0xFF52,#0,#0x0F
        bfldl 0xFF54,#0,#0xFF
        scxt PSW,#0xF000
        add r5,0xFE52
        mov 0xFE80,r5
        mov 0xFE88,r5
        mov 0xFE8A,r5
        bfldl 0xFFC0,#0xC0,#0x31
        bfldl 0xFF52,#0x0D,#0x0F
        bfldl 0xFF54,#0xDD,#0xFF
        push r6
        mov r6,r5
        calls 0x0079E4
        mov r6,r5
finish:
        pop r5
        movb RL0,#0x7C
        pop PSW
        bset 0xFD5E.11
        jmpa cc_UC,0x4DCC
; All slower/unused paths restore the same private crank register state.
slow:
        bset 0xFD5E.11
        mov r5,r6
        movb RL0,#0x7C
        bmov 0xFD00.6,0xFFC0.13
        jb 0xFD5E.1,exit
        bset 0xFD5E.1
        bset 0xFF46.6
        jb 0xFD00.14,reset
        cmp r6,#0x180
        jmpa cc_UGT,0x4D72
reset:
        movb RL6,#0x31
        andb 0xFABE,RL6
        movb RL6,#0x0E
        andb 0xFABE,RL6
        bset 0xFD00.14
exit:
        jmpa cc_UC,0x4DCC
reset_saved:
        bset 0xFD5E.11
        mov r5,r6
        movb RL0,#0x7C
        jmpr cc_UC,reset
skip_saved:
        bset 0xFD5E.11
        mov r5,r6
        movb RL0,#0x7C
        jmpr cc_UC,exit
