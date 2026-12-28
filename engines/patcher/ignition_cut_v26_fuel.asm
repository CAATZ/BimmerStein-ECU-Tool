; Option B. Enter by JMPS after the unchanged foreground decision.
; Keep unadjusted demand in transient history. Rejoin the native selected
; cylinder and latency calculation on all paths with its index in R5.
base {base}
        mov r4,{avg}
        mov {prev},r4
        movb RL4,0xD801
        andb RL4,#3
        jmpr cc_NE,save
        movb RL4,0xD80C
        cmpb RL4,#0xA1
        jmpa cc_NE,resume
save:
        push r1
        push r2
        push r3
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
        movbz r1,0xD801
        ; An active Launch fuel stage takes priority over either spark
        ; source. Recheck all three bits at publication, including on a cut
        ; retaining the same spark source. Leave the idle fast path alone.
        and r1,#7
        jmpa cc_EQ,native
        jb r1.2,native
        jnb r1.1,standalone
        movb RL6,{launch}
        movb RH6,{launch_hi}
        jmpr cc_UC,selected
standalone:
        movb RL6,{cut}
        movb RH6,{cut_hi}
selected:
        cmp r6,#819
        jmpa cc_C,native
        cmp r6,#7373
        jmpa cc_UGT,native
        cmp r6,#4096
        jmpa cc_EQ,native
        mov r14,{a}
        mov r15,{b}
        mov r2,{latency}
        mov r3,#0
        ; A nonzero residual matters even if every trim is neutral now.
        mov r8,{d0}
        or r8,{d1}
        or r8,{d2}
        or r8,{d3}
        or r8,{d4}
        or r8,{d5}
        mov r7,#128
        mov r4,0xDC28
        cmp r4,#0x8080
        jmpr cc_NE,scan
        cmp r4,0xDC2A
        jmpr cc_NE,scan
        cmp r4,0xDC2C
        jmpr cc_EQ,scanned
scan:
        mov r8,#1
        mov r5,#6
next_trim:
        sub r5,#1
        movb RL4,[r5+#0xDC28]
        cmpb RL4,RL7
        jmpr cc_ULE,skip
        movb RL7,RL4
skip:
        cmp r5,#0
        jmpr cc_NE,next_trim
scanned:
        cmp r6,#4096
        jmpr cc_C,scale
        mov r3,0xFA74
        cmp r3,#0
        jmpr cc_EQ,native
        ; Use 110 of 120 slots, or 97.5 on 1437806 where T4 can move
        ; the next compare forward by a full segment. See build_v26.render.
        ; Bound the result before latency, trim and the rounding reserve.
        mov r5,r3
        shr r5,#{period_shift}
        mov r4,r5
        shr r4,#2
        add r5,r4
        {finish_window}
        cmp r5,#4000
        jmpr cc_ULE,latency
        mov r5,#4000
latency:
        sub r5,r2
        jmpr cc_ULE,native
        cmp r7,#128
        jmpr cc_EQ,reserve
        add r7,#128
        mov r4,#256
        calla cc_UC,ceiling
        jmpr cc_UC,budget
reserve:
        sub r5,#1
budget:
        mov r7,r14
        cmp r7,r15
        jmpr cc_NC,larger
        mov r7,r15
larger:
        cmp r7,r5
        jmpr cc_NC,native
        mov r4,r5
        shr r4,#1
        cmp r7,r4
        jmpr cc_ULE,scale
        ; 0 < larger bank <= budget < 2*larger bank. Quotient fits.
        add r5,#1
        mov r4,#4096
        calla cc_UC,ceiling
        cmp r6,r5
        jmpr cc_ULE,scale
        mov r6,r5
scale:
        mov r12,r14
        calla cc_UC,adjust
        mov r14,r4
        mov r12,r15
        calla cc_UC,adjust
        mov r15,r4
        mov r11,#0xA1
        jmpr cc_UC,prepare
native:
        movb RL4,0xD80C
        cmpb RL4,#0xA1
        jmpa cc_NE,restore
        mov r11,#0xA0
        mov r3,#0
        mov r14,{a}
        mov r15,{b}
        mov r2,{latency}
        mov r8,#1
prepare:
        cmp r8,#0
        jmpr cc_EQ,publish
        mov r5,#0
channel:
        mov r12,r14
        jnb r5.0,even
        mov r12,r15
even:
        movb RL4,[r5+#0xDC28]
        ; Q8 equivalent of the native Q12 trim. Keep the same saturation.
        movbz r13,RL4
        add r13,#128
        mulu r12,r13
        mov r4,0xFE0C
        cmp r4,#256
        jmpr cc_C,fits
        mov r4,#0xFFFF
        jmpr cc_UC,delta
fits:
        shl r4,#8
        mov r13,0xFE0E
        shr r13,#8
        or r4,r13
delta:
        sub r4,r12
        mov [-r0],r4
        add r5,#1
        cmp r5,#6
        jmpr cc_C,channel
        mov r9,r14
        add r9,r2
        jmpr cc_NC,second
        mov r9,#0xFFFF
second:
        mov r10,r15
        add r10,r2
        jmpr cc_NC,publish
        mov r10,#0xFFFF
publish:
        mov r5,r14
        shr r5,#1
        mov r4,r15
        shr r4,#1
        add r5,r4
        scxt PSW,#0xF000
        cmp r11,#0xA0
        jmpr cc_EQ,commit
        movbz r4,0xD801
        and r4,#7
        cmp r1,r4
        jmpr cc_NE,changed
        cmp r2,{latency}
        jmpr cc_NE,changed
        cmp r3,#0
        jmpr cc_EQ,active
        cmp r3,0xFA74
        jmpr cc_NE,changed
        mov r4,{flags}
        and r4,#0xB575
        cmp r4,#0x1004
        jmpr cc_NE,changed
        mov r4,{supp1}
        or r4,{supp2}
        jmpr cc_NE,changed
        jb 0xFD00.12,changed
        jb 0xFD02.2,changed
        jb 0xFD02.3,changed
active:
        mov {avg},r5
        mov {a},r14
        mov {b},r15
        cmp r8,#0
        jmpr cc_EQ,status
commit:
        mov {ta},r9
        mov {tb},r10
        mov r4,[r0+]
        mov {d5},r4
        mov r4,[r0+]
        mov {d4},r4
        mov r4,[r0+]
        mov {d3},r4
        mov r4,[r0+]
        mov {d2},r4
        mov r4,[r0+]
        mov {d1},r4
        mov r4,[r0+]
        mov {d0},r4
status:
        mov r4,r11
        movb 0xD80C,RL4
        pop PSW
        jmpr cc_UC,restore
changed:
        pop PSW
        cmp r8,#0
        jmpa cc_EQ,native
        add r0,#12
        jmpa cc_UC,native
restore:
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
resume:
        movbz r5,{index}
        jmps {resume}
; floor((x*scale-1)/divisor). Only exact quotients lose a tick.
ceiling:
        mulu r5,r4
        divlu r7
        mov r5,0xFE0E
        mov r4,0xFE0C
        jmpr cc_NE,rounded
        sub r5,#1
rounded:
        ret
adjust:
        mov r4,r12
        cmp r12,#0
        jmpr cc_EQ,done
        mov r13,r6
        calls {scale}
        cmp r6,#4096
        jmpr cc_NC,done
        cmp r4,{minimum}
        jmpr cc_NC,done
        mov r4,{minimum}
        cmp r12,r4
        jmpr cc_NC,done
        mov r4,r12
done:
        ret
