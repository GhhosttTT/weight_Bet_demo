package com.weightloss.betting.ui.social

import android.os.Bundle
import com.weightloss.betting.databinding.ActivityLeaderboardBinding
import com.weightloss.betting.ui.base.BaseActivity

/** The private legacy screen stays closed until users can explicitly join a ranking. */
class LeaderboardActivity : BaseActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val binding = ActivityLeaderboardBinding.inflate(layoutInflater)
        setContentView(binding.root)

        setSupportActionBar(binding.toolbar)
        supportActionBar?.setDisplayHomeAsUpEnabled(true)
        binding.toolbar.setNavigationOnClickListener { finish() }
    }
}
