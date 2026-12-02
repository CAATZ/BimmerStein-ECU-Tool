; MS41.0 injector starts and supplemental shutoffs share explicit fixed-pulse ownership.
; Only T4 R0-R2 are private below the higher priority crank context.
base 0x3FA00
        jmpa cc_UC,primary
        jmpa cc_UC,catchup
        jmpa cc_UC,grouped
        jmpa cc_UC,supplement
        jmpa cc_UC,secondary_close
        jmpa cc_UC,catchup_end
        jmpa cc_UC,supplement_end
        jmpa cc_UC,prepare_native
        jmpa cc_UC,group_0
        jmpa cc_UC,group_1
        jmpa cc_UC,group_2
        jmpa cc_UC,group_3
        jmpa cc_UC,group_4
        jmpa cc_UC,group_5
        jmpa cc_UC,supplement_0
        jmpa cc_UC,supplement_1
        jmpa cc_UC,supplement_2
        jmpa cc_UC,supplement_3
        jmpa cc_UC,supplement_4
        jmpa cc_UC,supplement_5
        jmpa cc_UC,crank_bypass
        jmpa cc_UC,crank_interval

primary:
        ; Kept as a public scheduler entry alongside the other injector stubs.
        jmps 0x007A00

; A native supplemental pulse must obey its native secondary tooth.
secondary_close:
        push r6
        calls cc_owned
        jmpr cc_EQ,secondary_native
        mov r8,r7
        shr r8,#1
        shr r6,r8
        jnb r6.0,secondary_native
        pop r6
        jmps 0x0042B8
secondary_native:
        pop r6
        mov r8,[r7+#0xAA26]
        jmps 0x004288


cc_owned:
        movbz r6,0xFDD8
        jmpr cc_EQ,cc_done
        mov r6,0xFFC0
        cpl r6
        andb 0xFDD8,RL6
        movbz r6,0xFDD8
cc_done:
        rets

; T4 prunes completed fixed pulses and reserves the dispatch channels before
; CC15 can change either. The pin transaction rechecks the live spark source.
catchup:
        andb RH0,RH3
        andb RH0,RL1
        push PSW
        bclr 0xFF10.11
        mov r2,0xFFC0
        cpl r2
        andb 0xFDD8,RL2
        movbz r2,0xFDD8
        andb RL2,RH0
        cpl r2
        andb RH0,RL2
        andb RH3,RL2
        andb 0xFD05,RL2
        movb RL2,0xD80C
        cmpb RL2,#0xA1
        jmpr cc_EQ,catchup_special
        pop PSW
        jmps 0x00599E
catchup_special:
        movb 0xFDD9,RH0
        pop PSW
        jnb r0.8,catchup_next_0
        calls pin_0
        bclr r3.8
        bclr 0xFD04.8
catchup_next_0:
        jnb r0.9,catchup_next_1
        calls pin_1
        bclr r3.9
        bclr 0xFD04.9
catchup_next_1:
        jnb r0.10,catchup_next_2
        calls pin_2
        bclr r3.10
        bclr 0xFD04.10
catchup_next_2:
        jnb r0.11,catchup_next_3
        calls pin_3
        bclr r3.11
        bclr 0xFD04.11
catchup_next_3:
        jnb r0.12,catchup_next_4
        calls pin_4
        bclr r3.12
        bclr 0xFD04.12
catchup_next_4:
        jnb r0.13,catchup_next_5
        calls pin_5
        bclr r3.13
        bclr 0xFD04.13
catchup_next_5:
        jmps 0x005A6A
catchup_end:
        movb 0xFDD9,0xFF1C
        mov r2,0xFACE
        jmps 0x005A6E

; The grouped ISR owns a separate half-width calculation. If the mode
; changed after a fixed publication, use the saved native bases and
; preserve stock saturation upon adding the first latency correction.
grouped:
        push r6
        calls cc_owned
        orb RL6,0xFDD9
        movb 0xFDDA,RL6
        movb RL6,0xD80C
        cmpb RL6,#0xA1
        jmpr cc_EQ,grouped_saved
        pop r6
        mov r8,0xFACA
        jmps 0x0040F2
grouped_saved:
        pop r6
        mov r8,0xD820
        add r8,0xF0EA
        jmpr cc_NC,grouped_a
        mov r8,#0xFFFF
grouped_a:
        add r8,0xF0EA
        shr r8,#1
        mov r7,0xD822
        add r7,0xF0EA
        jmpr cc_NC,grouped_b
        mov r7,#0xFFFF
grouped_b:
        add r7,0xF0EA
        shr r7,#1
        jmps 0x004102


; A native supplement may extend a native pulse, but may never extend a fixed
; pulse. Reservation alone prevents a nested primary writer, not a shutdown.
supplement:
        push PSW
        bclr 0xFF10.11
        mov r2,0xFFC0
        cpl r2
        andb 0xFDD8,RL2
        movb RL2,0xD80C
        cmpb RL2,#0xA1
        jmpr cc_NE,supplement_stock
        movb RL2,RH3
        orb RL2,0xFD04
        cpl r2
        and r2,#0x003F
        movb 0xFDD9,RL2
        cpl r2
        orb RL2,0xFDD8
        jmpr cc_UC,supplement_mask
supplement_stock:
        movbz r2,0xFDD8
supplement_mask:
        movb 0xFDDB,RL2
        pop PSW
        mov r2,0xFACE
        movb RL0,0xFA80
        jmps 0x005A7E
supplement_end:
        movb 0xFDD9,0xFF1C
        jb 0xFD4E.10,supplement_cam
        jmps 0x005C7A
supplement_cam:
        jmps 0x005CB4

; Live native inhibits remain authoritative on each channel.
group_0:
        jb 0xFD04.0,group_0_skip
        jb 0xFDDA.0,group_0_skip
        jmps 0x004106
group_0_skip:
        jmps 0x00411E
group_1:
        jb 0xFD04.1,group_1_skip
        jb 0xFDDA.1,group_1_skip
        jmps 0x004122
group_1_skip:
        jmps 0x00413A
group_2:
        jb 0xFD04.2,group_2_skip
        jb 0xFDDA.2,group_2_skip
        jmps 0x00413E
group_2_skip:
        jmps 0x004156
group_3:
        jb 0xFD04.3,group_3_skip
        jb 0xFDDA.3,group_3_skip
        jmps 0x00415A
group_3_skip:
        jmps 0x004172
group_4:
        jb 0xFD04.4,group_4_skip
        jb 0xFDDA.4,group_4_skip
        jmps 0x004176
group_4_skip:
        jmps 0x00418E
group_5:
        jb 0xFD04.5,group_5_skip
        jb 0xFDDA.5,group_5_skip
        jmps 0x004192
group_5_skip:
        jmps 0x00427A

crank_bypass:
        ; The acquisition tail committed the live CC15 and cleared its
        ; request on the original instructions. Release the private latch.
        mov 0xD83E,0xFF1C
        pop 0xFE10
        reti

crank_interval:
        ; The CC15 vector saves the physical latch in its native CP delay
        ; slot. Four missing-position selectors use PCALL CC15 to snapshot
        ; the native incremented latch before their shared dispatch.
        cmpb RL0,#59
        jmpr cc_EQ,crank_generated
        cmpb RL0,#60
        jmpr cc_EQ,crank_generated
        cmpb RL0,#119
        jmpr cc_EQ,crank_generated
        cmpb RL0,#120
        jmpr cc_EQ,crank_generated
        push r6
        mov r6,0xD83E
        callr crank_consume
        pop r6
        jmpr cc_UC,crank_return
crank_generated:
        push r6
        mov r6,0xFE12
        mov r6,[r6+#4]
        callr crank_consume
        pop r6
        add 0xFE12,#4
crank_return:
        mov 0xD83E,0xFF1C
        pop 0xFE10
        bfldh 0xFF10,#0xF0,#0xF0
        reti

crank_consume:
        ; The vector acknowledges its original request. A distinct newer
        ; latch remains pending through this retirement. If an edge was
        ; already coalesced before the initial snapshot, consume it once.
        jnb 0xFF96.7,crank_period
        cmp r6,0xFE9E
        jmpr cc_NE,crank_period
        bclr 0xFF96.7
        cmp r6,0xFE9E
        jmpr cc_EQ,crank_period
        bset 0xFF96.7
crank_period:
        jnb 0xFD4E.15,crank_retire
        mov r8,r6
        sub r8,0xFA78
        cmp r8,#0x16E3
        jmpr cc_ULE,crank_retire
        mov 0xFF66,0xFF1C
        mov 0xFF46,0xFF1C
        mov 0xFF92,0xFF1C
        bfldl 0xFF58,#0,#0xF0
        mov 0xFF96,0xFF1C
        bfldh 0xFF58,#0xF0,#0
        mov 0xFF68,0xFF1C
        mov 0xFF48,0xFF1C
        bset 0xFD4E.0
crank_retire:
        mov 0xFA78,r6
        ret
supplement_0:
        jb r3.8,supplement_0_skip
        jb 0xFDDA.8,supplement_0_skip
        jmps 0x005A92
supplement_0_skip:
        jmps 0x005ADC
supplement_1:
        jb r3.9,supplement_1_skip
        jb 0xFDDA.9,supplement_1_skip
        jmps 0x005AE0
supplement_1_skip:
        jmps 0x005B2A
supplement_2:
        jb r3.10,supplement_2_skip
        jb 0xFDDA.10,supplement_2_skip
        jmps 0x005B2E
supplement_2_skip:
        jmps 0x005B78
supplement_3:
        jb r3.11,supplement_3_skip
        jb 0xFDDA.11,supplement_3_skip
        jmps 0x005B7C
supplement_3_skip:
        jmps 0x005BDA
supplement_4:
        jb r3.12,supplement_4_skip
        jb 0xFDDA.12,supplement_4_skip
        jmps 0x005BDE
supplement_4_skip:
        jmps 0x005C28
supplement_5:
        jb r3.13,supplement_5_skip
        jb 0xFDDA.13,supplement_5_skip
        jmps 0x005C2C
supplement_5_skip:
        jmps 0x005C76

; Input R0 is a one-channel bit, R1 is its two-byte table index. A changed
; priority source uses the ordinary upstream duration saved at publication.
; Carry skips a fixed start on a busy pin or an ordinary zero-width demand.
select_width:
        movb RL2,0xD801
        andb RL2,#3
        movb RH2,0xD830
        jnb r2.1,solo_source
        jb r2.9,live_source
        jmpr cc_UC,ordinary_width
solo_source:
        cmpb RL2,#1
        jmpr cc_NE,ordinary_width
        cmpb RH2,#1
        jmpr cc_NE,ordinary_width
live_source:
        mov r2,0xFFC0
        and r2,r0
        jmpr cc_EQ,no_pulse
        orb 0xFDD8,RL0
        jnb r1.1,even_bank
        mov r2,0xfacc
        jmpr cc_UC,add_trim
even_bank:
        mov r2,0xfaca
add_trim:
        mov r0,[r1+#0xfad2]
        add r2,r0
        bclr 0xFF10.1
        rets
ordinary_width:
        cpl r0
        andb 0xFDD8,RL0
        mov r2,[r1+#0xD824]
        jmpr cc_EQ,no_pulse
        bclr 0xFF10.1
        rets
no_pulse:
        bset 0xFF10.1
        rets

; A short deadline can equal T1 by the time mode 1 is armed. Retire the
; toggle before explicitly closing, even if the compare already fired.
pin_0:
        scxt PSW,#0xF000
        push r0
        push r1
        mov r0,#1
        mov r1,#0
        calls select_width
        jmpr cc_C,pin_return_0
        bfldl 0xFF52,#0,#0xF
        add r2,0xFE52
        mov 0xFE80,r2
        bclr 0xFFC0.0
        bfldl 0xFF52,#0xD,#0xF
        cmp r2,0xFE52
        jmpr cc_NE,pin_return_0
        bfldl 0xFF52,#0,#0xF
        bset 0xFFC0.0
pin_return_0:
        pop r1
        pop r0
        pop PSW
        rets

pin_1:
        scxt PSW,#0xF000
        push r0
        push r1
        mov r0,#2
        mov r1,#2
        calls select_width
        jmpr cc_C,pin_return_1
        bfldl 0xFF52,#0,#0xF0
        add r2,0xFE52
        mov 0xFE82,r2
        bclr 0xFFC0.1
        bfldl 0xFF52,#0xD0,#0xF0
        cmp r2,0xFE52
        jmpr cc_NE,pin_return_1
        bfldl 0xFF52,#0,#0xF0
        bset 0xFFC0.1
pin_return_1:
        pop r1
        pop r0
        pop PSW
        rets

pin_2:
        scxt PSW,#0xF000
        push r0
        push r1
        mov r0,#4
        mov r1,#4
        calls select_width
        jmpr cc_C,pin_return_2
        bfldh 0xFF52,#0xF,#0x0
        add r2,0xFE52
        mov 0xFE84,r2
        bclr 0xFFC0.2
        bfldh 0xFF52,#0xF,#0xD
        cmp r2,0xFE52
        jmpr cc_NE,pin_return_2
        bfldh 0xFF52,#0xF,#0x0
        bset 0xFFC0.2
pin_return_2:
        pop r1
        pop r0
        pop PSW
        rets

pin_3:
        scxt PSW,#0xF000
        push r0
        push r1
        mov r0,#8
        mov r1,#6
        calls select_width
        jmpr cc_C,pin_return_3
        bfldh 0xFF52,#0xF0,#0x0
        add r2,0xFE52
        mov 0xFE86,r2
        bclr 0xFFC0.3
        bfldh 0xFF52,#0xF0,#0xD0
        cmp r2,0xFE52
        jmpr cc_NE,pin_return_3
        bfldh 0xFF52,#0xF0,#0x0
        bset 0xFFC0.3
pin_return_3:
        pop r1
        pop r0
        pop PSW
        rets

pin_4:
        scxt PSW,#0xF000
        push r0
        push r1
        mov r0,#16
        mov r1,#8
        calls select_width
        jmpr cc_C,pin_return_4
        bfldl 0xFF54,#0,#0xF
        add r2,0xFE52
        mov 0xFE88,r2
        bclr 0xFFC0.4
        bfldl 0xFF54,#0xD,#0xF
        cmp r2,0xFE52
        jmpr cc_NE,pin_return_4
        bfldl 0xFF54,#0,#0xF
        bset 0xFFC0.4
pin_return_4:
        pop r1
        pop r0
        pop PSW
        rets

pin_5:
        scxt PSW,#0xF000
        push r0
        push r1
        mov r0,#32
        mov r1,#10
        calls select_width
        jmpr cc_C,pin_return_5
        bfldl 0xFF54,#0,#0xF0
        add r2,0xFE52
        mov 0xFE8A,r2
        bclr 0xFFC0.5
        bfldl 0xFF54,#0xD0,#0xF0
        cmp r2,0xFE52
        jmpr cc_NE,pin_return_5
        bfldl 0xFF54,#0,#0xF0
        bset 0xFFC0.5
pin_return_5:
        pop r1
        pop r0
        pop PSW
        rets


; Stage six ordinary widths on the native foreground R0 stack; the system
; interrupt stack and all installed patch RAM remain independent.
prepare_native:
        mov r5,#0
native_channel:
        jnb r5.0,native_even
        mov r12,0xecbe
        jmpr cc_UC,native_trim
native_even:
        mov r12,0xecbc
native_trim:
        movb RL4,[r5+#0xDC28]
        movbz r13,RL4
        shl r13,#4
        add r13,#0x800
        mulu r12,r13
        mov r4,0xFE0C
        cmp r4,#0x1000
        jmpr cc_C,native_fits
        mov r4,#0xFFFF
        jmpr cc_UC,native_delta
native_fits:
        shl r4,#4
        mov r13,0xFE0E
        shr r13,#12
        or r4,r13
native_delta:
        sub r4,r12
        add r12,r2
        jmpr cc_NC,native_sum
        mov r12,#0xFFFF
native_sum:
        add r4,r12
        mov [-r0],r4
        add r5,#1
        cmp r5,#6
        jmpr cc_C,native_channel
        rets
