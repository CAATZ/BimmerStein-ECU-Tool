; CC13 post-decrement counts 0 and 2+ cannot establish first synchronization.
; Both paths reach the original sensor test and first compare on the native state.
base 0x3CD56
        jnb 0xFD5E.1,skip
        jnb r4.15,second_guard
        jb 0xFD00.15,inhibited
        jb 0xFFC0.13,0x3CE3C
second_0e:
        bfldh 0xFF52,#0xFF,#0
        bfldl 0xFF52,#0,#0xF0
        mov r2,0xF68C
        add r2,0xFE52
        mov 0xFE82,r2
        mov 0xFE84,r2
        mov 0xFE86,r2
        bfldl 0xFFC0,#0xC0,#0x0E
        bfldh 0xFF52,#0xFF,#0xDD
        bfldl 0xFF52,#0xD0,#0xF0
        mov r4,#0x0E
        nop
        bset 0xFD00.15
        jmpr cc_UC,0x3CE6C
; Exact diagnostic tail, reached by the original relative branch.
diagnostic:
        subb 0xFA8E,0xFF1E
        pop CP
        bfldh PSW,#0xF0,#0xF0
        reti
; The valid dividing path branches here only when the post-decrement count is 1.
one:
        jnb 0xFD5E.1,first
        jnb r4.15,second_guard
        jb 0xFD00.15,inhibited
        jb 0xFFC0.13,0x3CE3C
        bfldh 0xFF52,#0xFF,#0
        bfldl 0xFF52,#0,#0xF0
        mov r2,0xF68C
        add r2,0xFE52
        mov 0xFE82,r2
        mov 0xFE84,r2
        mov 0xFE86,r2
        bfldl 0xFFC0,#0xC0,#0x0E
        bfldh 0xFF52,#0xFF,#0xDD
        bfldl 0xFF52,#0xD0,#0xF0
        mov r4,#0x0E
        nop
        bset 0xFD00.15
        jmpr cc_UC,0x3CE6C
skip:
        jmpa cc_UC,0x3CF84
second_guard:
        jb 0xFD00.15,inhibited
        mov r2,0xF68C
        jmpr cc_NE,protected_bank
        jb 0xFFC0.13,zero_31
        mov r2,0xFE52
        jmps 0x006356
zero_31:
        mov r2,0xFE52
        jmps 0x006358
protected_bank:
        jmps 0x006350
inhibited:
        jmps 0x006364
first:
        nop
        bset 0xFD5E.1
        bset 0xFF46.6
        mov r0,0xFA7C
        shl r0,#3
        mov 0xFA74,r0
        bset 0xFD02.3
        jb 0xFD00.14,reset
        mov r0,0xFA7C
        cmp r0,#0x180
        jmpa cc_UGT,0x3F584
reset:
        ; The native 31/0E ANDs have no common bits. Only the cam/crank
        ; scheduler and lower-priority T4 consume this byte.
        movb 0xFABE,0xFF1C
        movb RL2,#0x0E
        jmpr cc_UC,reset_state
reset_state:
        bset 0xFD00.14
        jmpa cc_UC,0x3CF84
