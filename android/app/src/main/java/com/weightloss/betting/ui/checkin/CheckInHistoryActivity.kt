package com.weightloss.betting.ui.checkin

import android.os.Bundle
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import android.widget.Toast
import androidx.activity.viewModels
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.ConcatAdapter
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.weightloss.betting.data.local.OfflineHistoryRow
import com.weightloss.betting.databinding.ActivityCheckInHistoryBinding
import com.weightloss.betting.ui.base.BaseActivity
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.Locale

@AndroidEntryPoint
class CheckInHistoryActivity : BaseActivity() {
    private lateinit var binding: ActivityCheckInHistoryBinding
    private val viewModel: CheckInHistoryViewModel by viewModels()
    private val serverAdapter = CheckInHistoryAdapter()
    private val localAdapter = LocalHistoryAdapter()
    private var localOnly = false
    private var renderedIdentity: com.weightloss.betting.data.remote.OnlineSessionIdentity? = null
    private var renderJob: Job? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityCheckInHistoryBinding.inflate(layoutInflater)
        setContentView(binding.root)
        localOnly = intent.getBooleanExtra("LOCAL_ONLY", false)
        val planId = intent.getStringExtra("PLAN_ID")
        if (!localOnly && planId.isNullOrBlank()) {
            Toast.makeText(this, "计划 ID 无效", Toast.LENGTH_SHORT).show(); finish(); return
        }
        if (localOnly) binding.toolbar.title = "本机记录"
        setSupportActionBar(binding.toolbar)
        supportActionBar?.setDisplayHomeAsUpEnabled(true)
        binding.toolbar.setNavigationOnClickListener { finish() }
        binding.recyclerView.layoutManager = LinearLayoutManager(this)
        binding.recyclerView.adapter = ConcatAdapter(localAdapter, serverAdapter)
        binding.btnRetry.setOnClickListener { viewModel.reload() }
        binding.btnServerRetry.setOnClickListener { viewModel.reload() }
        viewModel.state.observe(this) { state ->
            renderJob?.cancel()
            if (renderedIdentity != state.identity) {
                binding.recyclerView.visibility = View.GONE
                localAdapter.show(emptyList()); serverAdapter.submitList(null)
            }
            renderJob = lifecycleScope.launch {
                if (!viewModel.isCurrent(state.identity)) {
                    render(CheckInHistoryScreen()); return@launch
                }
                render(state)
            }
        }
        viewModel.open(planId, localOnly)
    }

    private fun render(state: CheckInHistoryScreen) {
        renderedIdentity = state.identity
        localAdapter.show(state.local)
        serverAdapter.submitList(if (localOnly || state.identity == null) null else state.server)
        val hasLocal = state.local.isNotEmpty()
        val hasServer = !localOnly && state.server.isNotEmpty()
        binding.recyclerView.visibility = if (hasLocal || hasServer) View.VISIBLE else View.GONE
        binding.progressBar.visibility = if (!localOnly && state.loading && !hasLocal && !hasServer) View.VISIBLE else View.GONE
        binding.errorState.visibility = if (!localOnly && state.error != null && !hasLocal && !hasServer) View.VISIBLE else View.GONE
        binding.tvError.text = state.error
        binding.serverNotice.visibility = if (!localOnly && (hasLocal || hasServer) && (state.loading || state.error != null)) View.VISIBLE else View.GONE
        binding.tvServerNotice.text = if (state.loading) "正在加载服务器历史" else state.error.orEmpty()
        binding.btnServerRetry.visibility = if (state.error != null) View.VISIBLE else View.GONE
        binding.emptyState.text = if (state.identity == null) "请先登录" else if (localOnly) "暂无本机记录" else "还没有打卡记录"
        binding.emptyState.visibility = if (!hasLocal && !hasServer && !state.loading && state.error == null) View.VISIBLE else View.GONE
    }

    override fun onSupportNavigateUp(): Boolean { finish(); return true }
}

private class LocalHistoryAdapter : RecyclerView.Adapter<LocalHistoryAdapter.Holder>() {
    private var rows: List<OfflineHistoryRow> = emptyList()
    fun show(value: List<OfflineHistoryRow>) { rows = value; notifyDataSetChanged() }
    override fun getItemCount() = if (rows.isEmpty()) 0 else rows.size + 1
    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): Holder {
        val text = TextView(parent.context)
        val padding = (12 * parent.resources.displayMetrics.density).toInt()
        text.setPadding(padding, padding, padding, padding)
        text.layoutParams = RecyclerView.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        return Holder(text)
    }
    override fun onBindViewHolder(holder: Holder, position: Int) {
        if (position == 0) { holder.text.text = "本机记录（不计入服务器打卡历史）"; return }
        val row = rows[position - 1]
        val time = SimpleDateFormat("yyyy-MM-dd HH:mm XXX", Locale.getDefault()).format(row.recordedAt)
        val day = row.day?.let { "打卡日 $it\n" }.orEmpty()
        holder.text.text = "${row.status}\n${day}记录时刻 $time（非归属日）\n计划 ${row.planId} · ${String.format(Locale.getDefault(), "%.1f kg", row.weight)}"
    }
    class Holder(val text: TextView) : RecyclerView.ViewHolder(text)
}
