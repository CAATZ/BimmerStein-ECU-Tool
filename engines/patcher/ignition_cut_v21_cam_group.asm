; CC13 and the special CC15 acquisition selectors use the same three-channel
; cam duration. The caller samples the native duration in R2/R6 and
; Timer 1 in R1. It opens an unowned positive group inline. Z still
; marks a zero request at entry (the inline P2 write sets bits 6/7).
base 0x7800
        jmpa cc_UC,cam_0e
        jmpa cc_UC,cam_31
        jmpa cc_UC,crank_0e
        jmpa cc_UC,crank_31
cam_0e:
        jmpa cc_EQ,zero_cam
        push r3
        mov r3,r2
        add r2,r1
        push r6
        mov r6,r2
        jmpr cc_UC,bank_0e
crank_0e:
        jmpa cc_EQ,zero_crank
        push r3
        mov r3,r6
        add r6,r1
        push r6

bank_0e:
        mov r1,r3
        push r4
        mov r4,0xFDD8
        jmpr cc_EQ,disarmed_0e
        ; A native pulse may retrigger. Protect a low fixed-owned pin
        ; and any T4 reservation, including one that has not opened yet.
        mov r3,0xFFC0
        cpl r3
        andb RL4,RL3
        orb RL4,RH4
        cpl r4
        and r4,#0x0E
        jmpa cc_EQ,done_0e
; A high eligible pin can shed its stale fixed-pulse owner.
        mov r3,r4
        cpl r3
        andb 0xFDD8,RL3
        cmp r4,#0x0E
        jmpr cc_NE,partial_0e
; Fast path when all three pins are available. Native cam sets P2.6/.7.
        bfldh 0xFF52,#0xFF,#0
        bfldl 0xFF52,#0,#0xF0
        bfldl 0xFFC0,#0xC0,#0x0E
disarmed_0e:
        mov r4,#0x0E
        mov 0xfe82,r6
        mov 0xfe84,r6
        mov 0xfe86,r6
        bfldh 0xFF52,#0xFF,#0xDD
        bfldl 0xFF52,#0xD0,#0xF0
        jmpr cc_UC,check_0e
partial_0e:
        bfldl 0xFFC0,#0xC0,#0
        jnb r4.1,skip_1
        bfldl 0xFF52,#0x0,#0xf0
        mov 0xfe82,r6
        bclr 0xFFC0.1
        bfldl 0xFF52,#0xd0,#0xf0
skip_1:
        jnb r4.2,skip_2
        bfldh 0xFF52,#0xf,#0x0
        mov 0xfe84,r6
        bclr 0xFFC0.2
        bfldh 0xFF52,#0xf,#0xd
skip_2:
        jnb r4.3,skip_3
        bfldh 0xFF52,#0xf0,#0x0
        mov 0xfe86,r6
        bclr 0xFFC0.3
        bfldh 0xFF52,#0xf0,#0xd0
skip_3:
check_0e:
; While the short critical section is executing, Timer 1 can wrap.
; A positive remaining interval no larger than the requested duration
; still has its hardware edge ahead of it. Otherwise retire this start.
        mov r3,r6
        sub r3,0xFE52
        jmpr cc_EQ,elapsed_0e
        cmp r3,r1
        jmpr cc_ULE,done_0e
elapsed_0e:
        jnb r4.1,closed_1
        bfldl 0xFF52,#0x0,#0xf0
        bset 0xFFC0.1
closed_1:
        jnb r4.2,closed_2
        bfldh 0xFF52,#0xf,#0x0
        bset 0xFFC0.2
closed_2:
        jnb r4.3,closed_3
        bfldh 0xFF52,#0xf0,#0x0
        bset 0xFFC0.3
closed_3:
done_0e:
        pop r4
        pop r6
        pop r3
        rets

cam_31:
        jmpa cc_EQ,zero_cam
        push r3
        mov r3,r2
        add r2,r1
        push r6
        mov r6,r2
        jmpr cc_UC,bank_31
crank_31:
        jmpa cc_EQ,zero_crank
        push r3
        mov r3,r6
        add r6,r1
        push r6
bank_31:
        mov r1,r3
        push r4
        mov r4,0xFDD8
        jmpr cc_EQ,disarmed_31
        mov r3,0xFFC0
        cpl r3
        andb RL4,RL3
        orb RL4,RH4
        cpl r4
        and r4,#0x31
        jmpa cc_EQ,done_31
        mov r3,r4
        cpl r3
        andb 0xFDD8,RL3
        cmp r4,#0x31
        jmpr cc_NE,partial_31
; Fast path when all three pins are available. Native cam sets P2.6/.7.
        bfldl 0xFF52,#0,#0x0F
        bfldl 0xFF54,#0,#0xFF
        bfldl 0xFFC0,#0xC0,#0x31
disarmed_31:
        mov r4,#0x31
        mov 0xfe80,r6
        mov 0xfe88,r6
        mov 0xfe8a,r6
        bfldl 0xFF52,#0x0D,#0x0F
        bfldl 0xFF54,#0xDD,#0xFF
        jmpr cc_UC,check_31
partial_31:
        bfldl 0xFFC0,#0xC0,#0
        jnb r4.0,skip_0
        bfldl 0xFF52,#0x0,#0xf
        mov 0xfe80,r6
        bclr 0xFFC0.0
        bfldl 0xFF52,#0xd,#0xf
skip_0:
        jnb r4.4,skip_4
        bfldl 0xFF54,#0x0,#0xf
        mov 0xfe88,r6
        bclr 0xFFC0.4
        bfldl 0xFF54,#0xd,#0xf
skip_4:
        jnb r4.5,skip_5
        bfldl 0xFF54,#0x0,#0xf0
        mov 0xfe8a,r6
        bclr 0xFFC0.5
        bfldl 0xFF54,#0xd0,#0xf0
skip_5:
check_31:
; While the short critical section is executing, Timer 1 can wrap.
; A positive remaining interval no larger than the requested duration
; still has its hardware edge ahead of it. Otherwise retire this start.
        mov r3,r6
        sub r3,0xFE52
        jmpr cc_EQ,elapsed_31
        cmp r3,r1
        jmpr cc_ULE,done_31
elapsed_31:
        jnb r4.0,closed_0
        bfldl 0xFF52,#0x0,#0xf
        bset 0xFFC0.0
closed_0:
        jnb r4.4,closed_4
        bfldl 0xFF54,#0x0,#0xf
        bset 0xFFC0.4
closed_4:
        jnb r4.5,closed_5
        bfldl 0xFF54,#0x0,#0xf0
        bset 0xFFC0.5
closed_5:
done_31:
        pop r4
        pop r6
        pop r3
        rets
zero_cam:
        mov r2,r1
        rets
zero_crank:
        mov r6,r1
        rets

; The clean CC15 caller has already programmed all three native compares.
; R6 may be reused to close only this bank when its masked start expired.
positive_0e:
        sub r6,0xFE52
        jmpr cc_EQ,close_0e
        cmp r6,0xF68C
        jmpr cc_ULE,positive_done_0e
close_0e:
        bfldh 0xFF52,#0xFF,#0
        bfldl 0xFF52,#0,#0xF0
        bfldl 0xFFC0,#0x0E,#0x0E
positive_done_0e:
        rets
positive_31:
        sub r6,0xFE52
        jmpr cc_EQ,close_31
        cmp r6,0xF68C
        jmpr cc_ULE,positive_done_31
close_31:
        bfldl 0xFF52,#0,#0x0F
        bfldl 0xFF54,#0,#0xFF
        bfldl 0xFFC0,#0x31,#0x31
positive_done_31:
        rets
