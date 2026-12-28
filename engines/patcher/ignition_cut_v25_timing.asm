; R2 is the protected inverse angle, RL4 the qualified mode or FF.
; Private CP is already selected. Leave R0 intact for serial preemption.
base {timing}
        jb r4.7,inactive
        mov r15,0xFE00
        mov DPP0,#4
        movbz r3,0xD804
        cmp r3,#3
        jmpr cc_NE,launch
        movbz r5,{cut_abs}
        movbz r6,{cut_rel}
        movbz r7,{cut_transition}
        movbz r8,{cut_limit}
        movbz r9,{cut_range}
        jmpr cc_UC,target
launch:
        cmp r3,#2
        jmpr cc_NE,fuel
        movbz r5,{lc_abs}
        movbz r6,{lc_rel}
        movbz r7,{lc_transition}
        movbz r8,{lc_limit}
        movbz r9,{lc_range}
        jmpr cc_UC,target
fuel:
        movbz r5,{fuel_abs}
        movbz r6,{fuel_rel}
        mov r7,#0
target:
        cmpb RL4,#0
        jmpr cc_NE,relative
        mov r4,#255
        sub r4,r5
        cmp r4,r2
        jmpr cc_ULE,finish
        jmpr cc_UC,slope
relative:
        mov r4,r2
        cmp r6,#64
        jmpr cc_UGT,finish
        add r4,r6
        cmp r4,#255
        jmpr cc_ULE,slope
        mov r4,#255
slope:
        cmp r7,#1
        jmpr cc_NE,finish
        cmp r9,#1
        jmpr cc_ULE,finish
        sub r8,r9
        movbz r5,{rpm}
        sub r5,r8
        jmpr cc_ULE,zero
        sub r9,#1
        cmp r5,r9
        jmpr cc_NC,finish
        sub r4,r2
        mov r10,0xFF0E
        mov r11,0xFE0C
        mov r12,0xFE0E
        mulu r4,r5
        divlu r9
        mov r4,0xFE0E
        mov 0xFE0E,r12
        mov 0xFE0C,r11
        mov 0xFF0E,r10
        add r4,r2
        jmpr cc_UC,finish
zero:
        mov r4,r2
finish:
        mov 0xFE00,r15
        jmps {compare}
inactive:
        jmps {release}
