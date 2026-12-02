; V21 matched sequential injector. R7 is the native two-byte channel index.
; The normal path has no calls. CC15 owns R6 while selecting the width and
; programming the deadline. R1, R2, R7 and the caller's interrupt level
; survive. RH0 and FD05 retire the dispatched channel's eligibility.
; Other families bind the same source to their native table, banks and exits.
base 0x7A00
        push r6
        mov r6,0xFDD8
        jmpr cc_EQ,free
        ; Prune completed fixed pulses and add the live T4 reservation.
        mov r6,0xFFC0
        cpl r6
        andb 0xFDD8,RL6
        mov r6,0xFDD8
        orb RL6,RH6
        movbz r6,RL6
        jmpr cc_EQ,free
        mov r8,r7
        shr r8,#1
        shr r6,r8
        jnb r6.0,free
        mov r6,#1
        shl r6,r8
        cpl r6
        andb RH0,RL6
        andb 0xFD05,RL6
        pop r6
        jmps 0x0042FC
free:
        movb RL6,0xD80C
        cmpb RL6,#0xA1
        jmpr cc_EQ,fixed
        pop r6
        mov r8,[r7+#0xAE06]
        jmps 0x00423C
fixed:
        pop r6
        push r7
        push r2
        ; Retain the previous dispatch fallback for malformed indexes.
        jb r7.0,last
        cmp r7,#10
        jmpr cc_ULE,select
last:
        mov r7,#10
select:
        mov r6,[r7+#0xA316]       ; native six-channel mask table
        scxt PSW,#0xF000
        movb RL2,0xD801
        movb RH2,0xD830
        jb r2.1,launch
        jnb r2.0,ordinary
        cmpb RH2,#1
        jmpr cc_EQ,live
ordinary:
        cpl r6
        andb 0xFDD8,RL6
        mov r6,[r7+#0xD824]
        jmpr cc_NE,dispatch
skip:
        pop PSW
        mov r6,[r7+#0xA316]
        cpl r6
        andb RH0,RL6
        andb 0xFD05,RL6
        mov r6,#0
        jmpa cc_UC,done
launch:
        jnb r2.9,ordinary
live:
        mov r2,0xFFC0
        and r2,r6
        jmpr cc_EQ,skip
        orb 0xFDD8,RL6
        mov r6,[r7+#0xFC28]
        jb r7.1,odd
        add r6,0xFC20
        jmpr cc_UC,dispatch
odd:
        add r6,0xFC22
dispatch:
        mov r2,r7
        add r2,#pins
        jmpi cc_UC,[r2]
pins:
        jmpr cc_UC,pin_0
        jmpr cc_UC,pin_1
        jmpr cc_UC,pin_2
        jmpr cc_UC,pin_3
        jmpr cc_UC,pin_4
        jmpr cc_UC,pin_5
pin_0:
        bfldl 0xFF52,#0x0,#0xF
        add r6,0xFE52
        mov 0xFE80,r6
        bclr 0xFFC0.0
        bfldl 0xFF52,#0xD,#0xF
        cmp r6,0xFE52
        jmpr cc_NE,finish_0
        bfldl 0xFF52,#0x0,#0xF
        bset 0xFFC0.0
finish_0:
        pop PSW
        bclr r0.8
        bclr 0xFD04.8
        jmpr cc_UC,done
pin_1:
        bfldl 0xFF52,#0x0,#0xF0
        add r6,0xFE52
        mov 0xFE82,r6
        bclr 0xFFC0.1
        bfldl 0xFF52,#0xD0,#0xF0
        cmp r6,0xFE52
        jmpr cc_NE,finish_1
        bfldl 0xFF52,#0x0,#0xF0
        bset 0xFFC0.1
finish_1:
        pop PSW
        bclr r0.9
        bclr 0xFD04.9
        jmpr cc_UC,done
pin_2:
        bfldh 0xFF52,#0xF,#0x0
        add r6,0xFE52
        mov 0xFE84,r6
        bclr 0xFFC0.2
        bfldh 0xFF52,#0xF,#0xD
        cmp r6,0xFE52
        jmpr cc_NE,finish_2
        bfldh 0xFF52,#0xF,#0x0
        bset 0xFFC0.2
finish_2:
        pop PSW
        bclr r0.10
        bclr 0xFD04.10
        jmpr cc_UC,done
pin_3:
        bfldh 0xFF52,#0xF0,#0x0
        add r6,0xFE52
        mov 0xFE86,r6
        bclr 0xFFC0.3
        bfldh 0xFF52,#0xF0,#0xD0
        cmp r6,0xFE52
        jmpr cc_NE,finish_3
        bfldh 0xFF52,#0xF0,#0x0
        bset 0xFFC0.3
finish_3:
        pop PSW
        bclr r0.11
        bclr 0xFD04.11
        jmpr cc_UC,done
pin_4:
        bfldl 0xFF54,#0x0,#0xF
        add r6,0xFE52
        mov 0xFE88,r6
        bclr 0xFFC0.4
        bfldl 0xFF54,#0xD,#0xF
        cmp r6,0xFE52
        jmpr cc_NE,finish_4
        bfldl 0xFF54,#0x0,#0xF
        bset 0xFFC0.4
finish_4:
        pop PSW
        bclr r0.12
        bclr 0xFD04.12
        jmpr cc_UC,done
pin_5:
        bfldl 0xFF54,#0x0,#0xF0
        add r6,0xFE52
        mov 0xFE8A,r6
        bclr 0xFFC0.5
        bfldl 0xFF54,#0xD0,#0xF0
        cmp r6,0xFE52
        jmpr cc_NE,finish_5
        bfldl 0xFF54,#0x0,#0xF0
        bset 0xFFC0.5
finish_5:
        pop PSW
        bclr r0.13
        bclr 0xFD04.13
done:
        pop r2
        pop r7
        jmps 0x0042FC
