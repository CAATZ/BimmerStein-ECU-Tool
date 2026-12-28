; V30. R0 is the native phase, RL1 the output mask. RH1 is dead after
; both calls. Both entries share the caller's saved R4 and DPP0.
base {extension}
        jmpr cc_UC,soft
        jmpr cc_UC,hard
soft:   mov r4,#1
        shl r4,r0
        jb 0xfd02.12,repeat_gate
        cplb RL4
        andb 0xD82F,RL4
        jb {flags}.8,permit
        ; RH1 = 1..16 solo, 17 inactive, 18..33 launch.
        ; Never index tune padding for a disabled or out-of-band source.
        cmpb RH1,#17
        jmpr cc_EQ,permit
        movbz r4,RH1
        movb RH1,[r4+#0x5A4F]
        jmpr cc_EQ,permit
        cmpb RH1,#16
        jmpr cc_UGT,permit
        ; Advance once per eligible primary. CMPI1 compares before
        ; increment, so a cursor at or above 16 wraps to zero.
        movbz r4,0xD82E
        cmpi1 r4,#16
        jmpr cc_C,store
        mov r4,#0
store:  mov DPP0,#{page}
        movb 0xD82E,RL4
        movb RH4,[r4+#{ranks}]
        cmpb RH4,RH1
        jmpr cc_NC,permit
        mov r4,#1
        shl r4,r0
        orb 0xD82F,RL4
        jmpr cc_UC,omit
repeat_gate:
        andb RL4,0xD82F
        jmpr cc_NE,omit
permit: movb RL4,#0xDF
        andb 0xD802,RL4
        pop DPP0
        pop r4
        andb 0xFF04,RL1
        jmps {permit}
        ; Only a fresh primary retires a previous partial decision.
        ; A repeat after a hard-only release can recharge as before.
hard:   jb 0xfd02.12,omit
        mov r4,#1
        shl r4,r0
        cplb RL4
        andb 0xD82F,RL4
omit:   pop DPP0
        mov r4,#0x0300
        mov 0xD806,r4
        mov 0xD80A,0xFF1C
        movb RL4,#{dirty}
        orb 0xD802,RL4
        jmps {omit}
