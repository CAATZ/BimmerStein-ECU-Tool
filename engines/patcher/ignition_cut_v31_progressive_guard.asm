; V31. R4 contains the selected curve index; RH1 its nonzero cut count.
; Clamp the usable domain to the selected owner's scalar settings. Reject
; stale out-of-band/over-maximum entries without changing hard-cut state.
; Use only the already-saved R4 and dead RH1. No additional stack or RAM.
base {guard}
        cmpb RL4,#17
        jmpr cc_ULE,solo
        subb RL4,#17
        movb RH4,0x5A73
        cmpb RH4,#16
        jmpr cc_UGT,bypass
        cmpb RL4,RH4
        jmpr cc_UGT,bypass
        movb RH4,0x5A74
        jmpr cc_UC,maximum
solo:   movb RH4,0x5A71
        cmpb RH4,#16
        jmpr cc_UGT,bypass
        cmpb RL4,RH4
        jmpr cc_UGT,bypass
        movb RH4,0x5A72
maximum:
        cmpb RH4,#16
        jmpr cc_UGT,bypass
        cmpb RH1,RH4
        jmpr cc_UGT,bypass
        jmps {rotate}
bypass: jmps {permit}
