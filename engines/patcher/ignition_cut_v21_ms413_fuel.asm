; V21.1 fixed base IPW within one synchronized sequential injector cycle.
; At snapshot and commit require the primary gap and acquired phase (.12/.2).
; Reject loss (.0), timing errors (.4/.5/.6), cam fallback (.10), and .13/.15.
; FD02.3 is the current provisional period; Task04 moves it into FD02.2.
; D80C=A0 native, A1 accepted fixed base, A2 requested override rejected.
; Prepare all six deltas with IRQs enabled; revalidate phase/period/request at commit.
; Six measured segments per injector cycle give floor(3*FA74/4) T1 ticks.
; Consumer hooks protect active channels against asynchronous changes.
base 0x3F400
        ; No fixed request and an already native publication need no cleanup.
        ; R4 is overwritten by the first instruction of the native tail.
        movb RL4,0xD801
        andb RL4,#3
        jmpr cc_NE,save_registers
        movb RL4,0xD80C
        cmpb RL4,#0xA0
        jmpa cc_EQ,native_tail
save_registers:
        push r1
        push r2
        push r3
        ; These foreground saves use the native R0 stack, leaving 16 bytes
        ; on the interrupt stack for crank, timer, coil and serial nesting.
        mov [-r0],r6
        mov [-r0],r7
        mov [-r0],r8
        mov [-r0],r9
        mov [-r0],r10
        mov [-r0],r11
        mov [-r0],r14
        mov [-r0],r15
        push DPP0
        mov DPP0,#4
        ; Read the complete eligibility snapshot atomically. Decode the
        ; flags, select the calibration and calculate the envelope after release.
        scxt PSW,#0xF000
        movbz r1,0xD801
        and r1,#3
        jmpr cc_EQ,masked_native
        movb RH1,0xFA80
        mov r2,0xF68E
        mov r3,0xFA74
        mov r6,0xFD5E
        mov r7,0xFC24
        or r7,0xFC26
        mov r8,0xFD00
        mov r9,0xFD02
        movb RL5,0xFA81
        movb RH5,0xFCA0
        mov r10,r5
        mov r11,0xFF50
        mov r12,0xFF46
        mov r13,0xFE46
        pop PSW
        movb RL4,RL1
        andb RL4,#2
        jmpr cc_EQ,select_standalone
        movb RL5,0x47E9
        movb RH5,0x47EA
        jmpr cc_UC,selected
select_standalone:
        movb RL5,0x2A68
        movb RH5,0x2A69
selected:
        cmp r5,#0xFFFF
        jmpa cc_EQ,native_snapshot
        and r6,#0xB575
        cmp r6,#0x1004
        jmpa cc_NE,rejected
        cmp r7,#0
        jmpa cc_NE,rejected
        jb r8.12,rejected
        and r9,#0x000C
        jmpa cc_NE,rejected
        mov r4,r10
        cmpb RL4,#0
        jmpa cc_NE,rejected
        cmpb RH1,#5
        jmpa cc_UGT,rejected
        cmpb RH4,#5
        jmpa cc_UGT,rejected
        and r11,#0x4F00
        cmp r11,#0x4300
        jmpa cc_NE,rejected
        and r12,#0x00CF
        cmp r12,#0x0041
        jmpa cc_NE,rejected
        cmp r3,#0
        jmpa cc_EQ,rejected
        cmp r3,r13
        jmpa cc_ULE,rejected
        mov r14,r5
        mov r15,r5
        ; x - ceil(x/4) gives floor(3*x/4) without a wide product.
        mov r5,r3
        sub r5,#1
        shr r5,#2
        cpl r5
        add r5,r3
        sub r5,r2
        jmpa cc_C,rejected
        cmp r5,#0
        jmpa cc_EQ,rejected
        sub r5,#1
        ; The bank timer adds latency before the signed cylinder trim.
        mov r4,r14
        add r4,r2
        jmpa cc_C,rejected
        jmpa cc_UC,prepare
masked_native:
        pop PSW
native_snapshot:
        mov r1,#0xA0
        jmpr cc_UC,restore_native
rejected:
        mov r1,#0xA2
restore_native:
        movb RL4,0xD80C
        cmpb RL4,#0xA1
        jmpr cc_EQ,cleanup
        movb 0xD80C,RL1
        jmpa cc_UC,restore_registers
cleanup:
        mov r3,#0
        mov r14,0xEF7E
        mov r15,0xEF80
        mov r2,0xF68E
prepare:
        mov r12,r14
        movbz r13,0xDC28
        shl r13,#4
        add r13,#0x800
        calls calculate
        jmpa cc_C,rejected
        mov r6,r4
        mov r12,r15
        movbz r13,0xDC29
        shl r13,#4
        add r13,#0x800
        calls calculate
        jmpa cc_C,rejected
        mov r7,r4
        mov r12,r14
        movbz r13,0xDC2A
        shl r13,#4
        add r13,#0x800
        calls calculate
        jmpa cc_C,rejected
        mov r8,r4
        mov r12,r15
        movbz r13,0xDC2B
        shl r13,#4
        add r13,#0x800
        calls calculate
        jmpa cc_C,rejected
        mov r9,r4
        mov r12,r14
        movbz r13,0xDC2C
        shl r13,#4
        add r13,#0x800
        calls calculate
        jmpa cc_C,rejected
        mov r10,r4
        mov r12,r15
        movbz r13,0xDC2D
        shl r13,#4
        add r13,#0x800
        calls calculate
        jmpa cc_C,rejected
        mov r11,r4
        cmp r3,#0
        jmpr cc_NE,fixed_prepared
        mov r12,r14
        add r12,r2
        jmpr cc_NC,cleanup_a
        mov r12,#0xFFFF
cleanup_a:
        mov r13,r15
        add r13,r2
        jmpr cc_NC,cleanup_b
        mov r13,#0xFFFF
cleanup_b:
        scxt PSW,#0xF000
        jmpa cc_UC,commit
fixed_prepared:
        calls 0x3FA1C
        ; No interrupt consumes the private fallback table until A1 is
        ; published. When it is already live, keep the old table intact
        ; and replace it under the same lock as the fixed bank values.
        mov r12,r0
        movb RL4,0xD80C
        cmpb RL4,#0xA1
        jmpr cc_NE,stage_fallback
        mov r4,0xEF7E
        cmp r4,0xD820
        jmpr cc_NE,prepare_publication
        mov r4,0xEF80
        cmp r4,0xD822
        jmpr cc_NE,prepare_publication
        mov r15,#0xD82E
        mov r5,#6
compare_fallback:
        mov r4,[r12+]
        mov r13,[r15]
        cmp r4,r13
        jmpr cc_NE,fallback_changed
        sub r15,#2
        sub r5,#1
        jmpr cc_NE,compare_fallback
        jmpr cc_UC,prepare_publication
fallback_changed:
        mov r12,r0
        jmpr cc_UC,prepare_publication
stage_fallback:
        callr copy_fallback
prepare_publication:
        mov r13,r14
        add r13,r2
        ; Both fixed banks have the same base. The snapshot proved that
        ; adding latency fits; the locked checks reconfirm the same latency.
        scxt PSW,#0xF000
        cmp r3,0xFA74
        jmpr cc_NE,changed
        cmp r2,0xF68E
        jmpr cc_NE,changed
        movbz r4,RH1
        cmp r4,0xFA80
        jmpr cc_NE,changed
        movb RL4,0xD801
        andb RL4,#3
        cmpb RL4,RL1
        jmpr cc_NE,changed
        mov r4,0xFD5E
        and r4,#0xB575
        cmp r4,#0x1004
        jmpr cc_NE,changed
        mov r4,0xFC24
        or r4,0xFC26
        jmpr cc_NE,changed
        jb 0xFD00.12,changed
        jb 0xFD02.2,changed
        jb 0xFD02.3,changed
        movb RL4,0xFCA0
        cmpb RL4,#5
        jmpr cc_UGT,changed
        mov r4,0xFF50
        and r4,#0x4F00
        cmp r4,#0x4300
        jmpr cc_NE,changed
        mov r4,0xFF46
        and r4,#0x00CF
        cmp r4,#0x0041
        jmpr cc_NE,changed
        cmp r3,0xFE46
        jmpr cc_ULE,changed
        movb 0xD830,RL1
        ; R12 reached the end only if the fallback is already complete.
        cmp r12,r0
        calla cc_EQ,copy_fallback
        add r0,#12
        mov r1,#0xA1
        mov r15,r14
        mov r12,r13
commit:
        mov 0xEF7E,r14
        mov 0xEF80,r15
        mov 0xFC20,r12
        mov 0xFC22,r13
        mov 0xFC28,r6
        mov 0xFC2A,r7
        mov 0xFC2C,r8
        mov 0xFC2E,r9
        mov 0xFC30,r10
        mov 0xFC32,r11
        movb 0xD80C,RL1
        pop PSW
        jmpr cc_UC,restore_registers
changed:
        add r0,#12
        pop PSW
        jmpa cc_UC,rejected
restore_registers:
        pop DPP0
        mov r15,[r0+]
        mov r14,[r0+]
        mov r11,[r0+]
        mov r10,[r0+]
        mov r9,[r0+]
        mov r8,[r0+]
        mov r7,[r0+]
        mov r6,[r0+]
        pop r3
        pop r2
        pop r1
        jmpa cc_UC,native_tail
copy_fallback:
        mov r4,[r12+]
        mov 0xD82E,r4
        mov r4,[r12+]
        mov 0xD82C,r4
        mov r4,[r12+]
        mov 0xD82A,r4
        mov r4,[r12+]
        mov 0xD828,r4
        mov r4,[r12+]
        mov 0xD826,r4
        mov r4,[r12+]
        mov 0xD824,r4
        mov r4,0xEF7E
        mov 0xD820,r4
        mov r4,0xEF80
        mov 0xD822,r4
        ret
calculate:
        mulu r12,r13
        mov r4,0xFE0C
        cmp r4,#0x1000
        jmpr cc_C,product_fits
        mov r4,#0xFFFF
        jmpr cc_UC,product_ready
product_fits:
        shl r4,#4
        mov r13,0xFE0E
        shr r13,#12
        or r4,r13
product_ready:
        cmp r3,#0
        jmpr cc_EQ,delta
        cmp r4,r5
        jmpr cc_UGT,invalid
        cmp r4,#0
        jmpr cc_NE,delta
        cmp r2,#0
        jmpr cc_EQ,invalid
delta:
        sub r4,r12
        bclr 0xFF10.1
        rets
invalid:
        bset 0xFF10.1
        rets
native_tail:
        mov r4,0xEF7C
        mov 0xEF82,r4
        movbz r5,0xFCA0
        movb RL4,[r5+#0xABCE]
        jmpr cc_NE,native_bank2
        mov r12,0xEF7E
        movbz r4,0xFCA0
        movb RL5,[r4+#0xDC28]
        movbz r13,RL5
        shl r13,#4
        add r13,#0x800
        calls 0x346DC
        sub r4,0xEF7E
        movbz r5,0xFCA0
        shl r5,#1
        mov [r5+#0xFC28],r4
        jmpr cc_UC,native_latency
native_bank2:
        mov r12,0xEF80
        movbz r4,0xFCA0
        movb RL5,[r4+#0xDC28]
        movbz r13,RL5
        shl r13,#4
        add r13,#0x800
        calls 0x346DC
        sub r4,0xEF80
        movbz r5,0xFCA0
        shl r5,#1
        mov [r5+#0xFC28],r4
native_latency:
        mov r12,0xEF7C
        mov r13,0xF68E
        calls 0x34484
        mov 0xEF7C,r4
        mov r12,0xEF7E
        mov r13,0xF68E
        calls 0x34484
        mov 0xFC20,r4
        mov r12,0xEF80
        mov r13,0xF68E
        calls 0x34484
        mov 0xFC22,r4
        rets
