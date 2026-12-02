; The native caller replaces R1 after its charge-mask transaction.
; Keep the two source bits in RH1 until the decision is complete.
; Evaluate both spark sources at the native charge transaction, sharing one
; calibration page switch. D802.6 admits Launch Spark. D802.5 records an omission.
base 0x3f800
        push r4
        movb RH1,0xD801
        xorb RH1,#0xA0
        scxt DPP0,#4
        cmpb RH1,#0x10
        jmpr cc_NC,restore_stock
        movb RL4,0x2a65
        jmpr cc_N,clear_solo
        jmpr cc_EQ,solo_rpm
        cmpb RL4,#1
        jmpr cc_NE,pin81
        jnb 0xfd60.9,clear_solo
        jmpr cc_UC,solo_rpm
pin81:  cmpb RL4,#2
        jmpr cc_NE,pin82
        jnb 0xfd60.8,clear_solo
        jmpr cc_UC,solo_rpm
pin82:  cmpb RL4,#4
        jmpr cc_NE,clear_solo
        jnb 0xfd60.7,clear_solo
solo_rpm:
        movb RH4,0x2a66
        cmpb RH4,0xfc3c
        jmpr cc_UGT,solo_below
solo_above:
        movb RL4,0xD802
        jb r4.6,solo_with_launch
        bfldh r1,#0xF3,#0xA1
publish_cut:
        movb 0xD801,RH1
        pop DPP0
        mov r4,#0x0300
        mov 0xD806,r4
        mov 0xD80A,0xFF1C
        movb RL4,#63
        orb 0xD802,RL4
        cmp r0,#5
        jmpr cc_UGT,cut_done
        cpl r1
        andb RL1,#0x7D
        orb 0xD834,RL1
cut_done:
        pop r4
        rets
solo_below:
        jnb r1.8,clear_solo
        movb RL4,0x2a67
        cmpb RL4,RH4
        jmpr cc_NC,clear_solo
        subb RH4,RL4
        cmpb RH4,0xfc3c
        jmpr cc_UGT,clear_solo
        jmpr cc_UC,solo_above
clear_solo:
        movb RL4,0xD802
        jnb r4.6,no_sources
        bfldh r1,#0xF3,#0xA2
launch_enabled:
        jb 0xFD30.4,clear_launch
        jnb 0xfdb6.6,clear_launch
        movb RH4,0x352f
        cmpb RH4,0xfc3c
        jmpr cc_ULE,publish_cut
        movb RL4,0xD801
        jnb r4.1,clear_launch
        movb RL4,0x3534
        cmpb RL4,RH4
        jmpr cc_NC,clear_launch
        subb RH4,RL4
        cmpb RH4,0xfc3c
        jmpr cc_UGT,clear_launch
        jmpr cc_UC,publish_cut
solo_with_launch:
        bfldh r1,#0xF3,#0xA3
        jmpr cc_UC,launch_enabled
clear_launch:
        bclr r1.9
        jb r1.8,publish_cut
        jmpr cc_UC,clear_state
no_sources:
        ; Both charge sources are ineligible. Preserve the other marker bits.
        bfldh r1,#0xF3,#0xA0
clear_state:
        movb 0xD801,RH1
        movb RL4,#0xDF
        andb 0xD802,RL4
restore_stock:
        pop DPP0
        pop r4
        andb 0xD834,RL1
        andb 0xFF04,RL1
        rets
