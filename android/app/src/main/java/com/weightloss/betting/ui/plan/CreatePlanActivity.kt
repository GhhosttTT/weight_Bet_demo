package com.weightloss.betting.ui.plan

import android.content.Intent
import android.os.Bundle
import android.view.View
import android.widget.Toast
import androidx.activity.viewModels
import com.google.android.material.datepicker.CalendarConstraints
import com.google.android.material.datepicker.DateValidatorPointForward
import com.google.android.material.datepicker.MaterialDatePicker
import com.weightloss.betting.R
import com.weightloss.betting.databinding.ActivityCreatePlanBinding
import com.weightloss.betting.ui.base.BaseActivity
import com.weightloss.betting.ui.payment.ChargeActivity
import dagger.hilt.android.AndroidEntryPoint
import java.text.SimpleDateFormat
import java.util.*

@AndroidEntryPoint
class CreatePlanActivity : BaseActivity() {
    
    private lateinit var binding: ActivityCreatePlanBinding
    private val viewModel: CreatePlanViewModel by viewModels()
    
    private val displayDateFormat = SimpleDateFormat("yyyy-MM-dd", Locale.getDefault()).apply {
        timeZone = TimeZone.getTimeZone("UTC")
    }
    private var startDate: Date? = null
    private var endDate: Date? = null
    private var pendingInviteeId: String? = null
    
    companion object {
        private const val REQUEST_CODE_CHARGE = 1001
    }
    
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityCreatePlanBinding.inflate(layoutInflater)
        setContentView(binding.root)
        
        setupToolbar()
        setupObservers()
        setupListeners()
        supportFragmentManager.setFragmentResultListener(
            InviteFriendDialog.RESULT_PRE_CREATE_INVITE,
            this
        ) { _, result ->
            pendingInviteeId = result.getString(InviteFriendDialog.RESULT_INVITEE_ID)
            createPlan()
        }
    }
    
    private fun setupToolbar() {
        binding.toolbar.setNavigationOnClickListener {
            finish()
        }
    }
    
    private fun setupObservers() {
        viewModel.createPlanState.observe(this) { state ->
            when (state) {
                is CreatePlanState.Idle -> {
                    binding.progressBar.visibility = View.GONE
                    binding.btnCreate.isEnabled = true
                }
                is CreatePlanState.Loading -> {
                    binding.tvCreateStatus.visibility = View.GONE
                    binding.progressBar.visibility = View.VISIBLE
                    binding.btnCreate.isEnabled = false
                }
                is CreatePlanState.Success -> {
                    binding.progressBar.visibility = View.GONE
                    Toast.makeText(this, "计划创建成功", Toast.LENGTH_SHORT).show()
                    val intent = Intent(this, PlanDetailActivity::class.java)
                    intent.putExtra("PLAN_ID", state.plan.id)
                    intent.putExtra("SHOW_INVITE", false)
                    startActivity(intent)
                    finish()
                }
                is CreatePlanState.PaymentRequired -> {
                    binding.progressBar.visibility = View.GONE
                    binding.btnCreate.isEnabled = true
                    Toast.makeText(this, state.message, Toast.LENGTH_LONG).show()
                    val intent = Intent(this, ChargeActivity::class.java)
                    intent.putExtra("required_amount", state.requiredAmount)
                    startActivityForResult(intent, REQUEST_CODE_CHARGE)
                }
                CreatePlanState.OutcomeUnknown -> {
                    binding.progressBar.visibility = View.GONE
                    binding.btnCreate.isEnabled = false
                    binding.btnCreate.visibility = View.GONE
                    binding.btnVerifyCreatedPlans.visibility = View.VISIBLE
                    showCreateStatus(getString(R.string.create_plan_result_unknown))
                }
                is CreatePlanState.Error -> {
                    binding.progressBar.visibility = View.GONE
                    binding.btnCreate.isEnabled = true
                    showCreateStatus(state.message)
                }
            }
        }
    }
    
    private fun setupListeners() {
        binding.etDateRange.setOnClickListener {
            showDateRangePicker()
        }
        
        binding.btnVerifyCreatedPlans.setOnClickListener {
            startActivity(Intent(this, PlanListActivity::class.java)
                .putExtra(PlanListActivity.EXTRA_VERIFY_CREATION, true))
        }
        binding.btnCreate.setOnClickListener {
            createPlan()
        }
    }
    
    private fun showDateRangePicker() {
        
        val constraintsBuilder = CalendarConstraints.Builder()
            .setValidator(DateValidatorPointForward.now())
        
        val datePicker = MaterialDatePicker.Builder.dateRangePicker()
            .setTitleText("选择计划日期")
            .setCalendarConstraints(constraintsBuilder.build())
            .build()
        
        datePicker.addOnPositiveButtonClickListener { selection ->
            val startMillis = selection.first
            val endMillis = selection.second
            
            val startCalendar = Calendar.getInstance(TimeZone.getTimeZone("UTC"))
            startCalendar.timeInMillis = startMillis
            
            val endCalendar = Calendar.getInstance(TimeZone.getTimeZone("UTC"))
            endCalendar.timeInMillis = endMillis
            
            startDate = startCalendar.time
            endDate = endCalendar.time
            
            val startStr = displayDateFormat.format(startDate)
            val endStr = displayDateFormat.format(endDate)
            binding.etDateRange.setText("$startStr 至 $endStr")
        }
        
        datePicker.show(supportFragmentManager, "DATE_RANGE_PICKER")
    }
    
    private fun showCreateStatus(message: String) {
        binding.tvCreateStatus.text = message
        binding.tvCreateStatus.visibility = View.VISIBLE
        binding.root.post { binding.root.smoothScrollTo(0, binding.root.getChildAt(0).bottom) }
    }

    private fun createPlan() {
        if (viewModel.isCreationLocked()) return
        val betAmount = binding.etBetAmount.text.toString()
        val initialWeight = binding.etInitialWeight.text.toString()
        val targetWeight = binding.etTargetWeight.text.toString()
        val description = binding.etDescription.text.toString().takeIf { it.isNotBlank() }
        
        viewModel.validateDraft(betAmount, startDate, endDate, initialWeight, targetWeight)?.let {
            showCreateStatus(it)
            return
        }
        binding.tvCreateStatus.visibility = View.GONE

        if (pendingInviteeId.isNullOrBlank()) {
            val tag = "PreCreateInviteDialog"
            if (!supportFragmentManager.isStateSaved && supportFragmentManager.findFragmentByTag(tag) == null) {
                InviteFriendDialog.newInstanceForPreCreate().showNow(supportFragmentManager, tag)
            }
            return
        }

        viewModel.createPlan(
            betAmount = betAmount,
            startDate = startDate!!,
            endDate = endDate!!,
            initialWeight = initialWeight,
            targetWeight = targetWeight,
            description = description,
            inviteeId = pendingInviteeId
        )
    }
    
    override fun onSupportNavigateUp(): Boolean {
        finish()
        return true
    }
    
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == REQUEST_CODE_CHARGE && resultCode == RESULT_OK) {
            // 充值成功后自动重试创建计划
            Toast.makeText(this, "充值成功,正在重新创建计划...", Toast.LENGTH_SHORT).show()
            createPlan()
        }
    }
}
